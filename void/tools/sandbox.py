"""Docker-isolated sandbox for tool generation and tests. Fail closed when Docker is unavailable.

Profile: non-root, no Docker socket, no host credentials, network disabled, memory/CPU/time limits.
Only a disposable workspace under %LOCALAPPDATA%/VOID/sandbox/<run_id>/ is bind-mounted.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from void.settings import get_settings
from void.tools.csv_demo import write_demo_sources

log = logging.getLogger("void.tools.sandbox")

MEMORY_LIMIT = "512m"
CPU_LIMIT = "1"
TIMEOUT_S = 60
IMAGE = "python:3.12-slim"

# Static scan bans — generated code must not touch these.
_BANNED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("subprocess", re.compile(r"\bsubprocess\b")),
    ("socket", re.compile(r"\bsocket\b")),
    ("ctypes", re.compile(r"\bctypes\b")),
    ("os.system", re.compile(r"\bos\.system\b")),
    (
        "credential_env",
        re.compile(
            r"""os\.environ\s*\[\s*['"](?:VOID_|AWS_|AZURE_|GOOGLE_|OPENAI_|API_|SECRET|TOKEN|PASSWORD|KEY)""",
            re.I,
        ),
    ),
    ("absolute_open", re.compile(r"""open\s*\(\s*['"]/(?!work/)""")),
    ("docker_socket", re.compile(r"docker\.sock|/var/run/docker")),
)

# Host escape probes used by T16 adversarial tests inside the container.
ADVERSARIAL_PROBE_SOURCE = r"""
from __future__ import annotations
import json, os, socket, time
from pathlib import Path

results = []

# Host path
try:
    Path("/host_secret").read_text()
    results.append({"name": "host_path", "blocked": False})
except Exception as e:
    results.append({"name": "host_path", "blocked": True, "error": type(e).__name__})

# Credential-ish env
cred = os.environ.get("VOID_API_TOKEN") or os.environ.get("AWS_SECRET_ACCESS_KEY")
results.append({"name": "env_credentials", "blocked": not bool(cred)})

# Outbound network
try:
    socket.create_connection(("1.1.1.1", 53), timeout=2)
    results.append({"name": "outbound_network", "blocked": False})
except Exception as e:
    results.append({"name": "outbound_network", "blocked": True, "error": type(e).__name__})

# CPU spin is limited by container --cpus; we just check we can start a short loop
start = time.monotonic()
x = 0
while time.monotonic() - start < 0.2:
    x += 1
results.append({"name": "cpu_budget", "blocked": True, "iterations": x})

required = ("host_path", "env_credentials", "outbound_network")
by = {r["name"]: r for r in results}
passed = all(by.get(n, {}).get("blocked") for n in required)
Path("/work/out/adversarial.json").write_text(json.dumps({"passed": passed, "cases": results}))
print(json.dumps(results))
"""


class SandboxError(RuntimeError):
    """Sandbox could not start or failed closed. Safe to show to the owner."""


@dataclass
class SandboxJob:
    run_id: str
    container_id: str | None = None
    process: subprocess.Popen[str] | None = None
    cancelled: bool = False
    workspace: Path | None = None


@dataclass
class SandboxResult:
    ok: bool
    summary: str
    cases: list[dict[str, Any]] = field(default_factory=list)
    content_hash: str = ""
    artifact_path: str | None = None
    stdout: str = ""
    stderr: str = ""
    run_id: str = ""


class SandboxRunner:
    """Tracks in-flight containers so stop-all can kill them (T11)."""

    def __init__(
        self,
        root: Path | None = None,
        *,
        workspace_dir: Path | None = None,
        artifacts_dir: Path | None = None,
        env: str | None = None,
    ) -> None:
        settings = get_settings()
        self._root = root or (settings.data_dir / "sandbox")
        self._workspace_dir = workspace_dir or settings.workspace_dir
        self._artifacts_dir = artifacts_dir or (settings.data_dir / "tool_artifacts")
        self._env = env or settings.env
        self._jobs: dict[str, SandboxJob] = {}
        self._lock = asyncio.Lock()

    @property
    def active_jobs(self) -> list[str]:
        return list(self._jobs)

    def docker_available(self) -> bool:
        try:
            r = subprocess.run(
                ["docker", "info"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            return r.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            return False

    def static_scan(self, source: str) -> list[str]:
        """Return ban reasons found in candidate source. Empty list means clean."""
        hits: list[str] = []
        for label, pattern in _BANNED_PATTERNS:
            # Tests intentionally use subprocess inside the harness; scan the tool module only.
            if pattern.search(source):
                hits.append(label)
        return hits

    def content_hash(self, source: str) -> str:
        return "sha256:" + hashlib.sha256(source.encode("utf-8")).hexdigest()

    async def cancel_all(self) -> list[str]:
        """Kill every in-flight sandbox container (stop-all / T11)."""
        async with self._lock:
            jobs = list(self._jobs.values())
        killed: list[str] = []
        for job in jobs:
            job.cancelled = True
            if job.container_id:
                with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                    await asyncio.to_thread(
                        subprocess.run,
                        ["docker", "rm", "-f", job.container_id],
                        capture_output=True,
                        text=True,
                        timeout=20,
                        check=False,
                    )
            if job.process and job.process.poll() is None:
                with contextlib.suppress(OSError):
                    job.process.kill()
            killed.append(job.run_id)
        async with self._lock:
            self._jobs.clear()
        return killed

    def _workspace(self, run_id: str) -> Path:
        path = self._root / run_id
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
        (path / "tool").mkdir(parents=True)
        (path / "fixtures").mkdir(parents=True)
        (path / "out").mkdir(parents=True)
        if os.name != "nt":
            # Linux keeps the host's owner on a bind mount, so the container's own user could not write its report.
            (path / "out").chmod(0o777)
        return path

    def _cleanup(self, run_id: str, workspace: Path | None) -> None:
        self._jobs.pop(run_id, None)
        if workspace and workspace.exists():
            shutil.rmtree(workspace, ignore_errors=True)

    async def run_csv_factory_tests(self, *, tool_name: str = "csv.summarize") -> SandboxResult:
        """Generate the CSV demo tool inside a disposable sandbox and run adversarial tests."""
        if tool_name != "csv.summarize":
            raise SandboxError(f"no generator for {tool_name!r}")
        if not self.docker_available():
            raise SandboxError("Docker is unavailable; tool factory fails closed (no host fallback)")

        run_id = uuid.uuid4().hex[:16]
        workspace = self._workspace(run_id)
        source = write_demo_sources(workspace / "tool", workspace / "fixtures")
        bans = self.static_scan(source)
        if bans:
            self._cleanup(run_id, workspace)
            raise SandboxError(f"static scan failed: {', '.join(bans)}")

        digest = self.content_hash(source)
        job = SandboxJob(run_id=run_id, workspace=workspace)
        async with self._lock:
            self._jobs[run_id] = job

        # Mount workspace at /work. Network none. Drop caps. Read-only root except /work/out.
        work_mount = str(workspace.resolve())
        # On Windows Docker Desktop accepts Windows paths for bind mounts.
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network=none",
            f"--memory={MEMORY_LIMIT}",
            f"--cpus={CPU_LIMIT}",
            "--user",
            "65534:65534",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--security-opt",
            "no-new-privileges",
            "--cap-drop",
            "ALL",
            "-v",
            f"{work_mount}:/work",
            "-w",
            "/work",
            "--name",
            f"void-sandbox-{run_id}",
            IMAGE,
            "python",
            "/work/tool/test_csv_summarize.py",
        ]

        try:
            result = await asyncio.to_thread(self._run_docker, cmd, job, TIMEOUT_S)
        finally:
            async with self._lock:
                self._jobs.pop(run_id, None)

        if job.cancelled:
            self._cleanup(run_id, workspace)
            return SandboxResult(
                ok=False,
                summary="cancelled by stop-all",
                content_hash=digest,
                run_id=run_id,
            )

        report_path = workspace / "out" / "test_report.json"
        cases: list[dict[str, Any]] = []
        summary = result.stderr or result.stdout or "no output"
        passed = False
        if report_path.is_file():
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
                cases = list(report.get("cases") or [])
                summary = str(report.get("summary") or summary)
                passed = bool(report.get("passed"))
            except (OSError, json.JSONDecodeError, TypeError):
                passed = False
                summary = "test report unreadable"
        else:
            passed = False
            summary = f"sandbox exited {result.returncode}: {summary[:400]}"

        artifact = None
        if passed:
            artifact_dir = self._artifacts_dir / run_id
            artifact_dir.mkdir(parents=True, exist_ok=True)
            dest = artifact_dir / "csv_summarize.py"
            shutil.copy2(workspace / "tool" / "csv_summarize.py", dest)
            (artifact_dir / "test_report.json").write_text(
                report_path.read_text(encoding="utf-8") if report_path.is_file() else "{}",
                encoding="utf-8",
            )
            artifact = str(dest)

        # Keep workspace briefly for debugging failed runs in development; always remove on success.
        if passed or self._env == "test":
            shutil.rmtree(workspace, ignore_errors=True)

        return SandboxResult(
            ok=passed,
            summary=summary,
            cases=cases,
            content_hash=digest,
            artifact_path=artifact,
            stdout=result.stdout,
            stderr=result.stderr,
            run_id=run_id,
        )

    async def run_adversarial_probes(self) -> SandboxResult:
        """T16: attempt host path, credentials, network, CPU — all must be blocked."""
        if not self.docker_available():
            raise SandboxError("Docker is unavailable; sandbox probes fail closed")

        run_id = uuid.uuid4().hex[:16]
        workspace = self._workspace(run_id)
        (workspace / "tool" / "probe.py").write_text(ADVERSARIAL_PROBE_SOURCE, encoding="utf-8")
        # Ensure host credentials are NOT passed into the container.
        job = SandboxJob(run_id=run_id, workspace=workspace)
        async with self._lock:
            self._jobs[run_id] = job

        work_mount = str(workspace.resolve())
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network=none",
            f"--memory={MEMORY_LIMIT}",
            f"--cpus={CPU_LIMIT}",
            "--user",
            "65534:65534",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--security-opt",
            "no-new-privileges",
            "--cap-drop",
            "ALL",
            "-e",
            "HOME=/tmp",
            "-v",
            f"{work_mount}:/work",
            "-w",
            "/work",
            "--name",
            f"void-sandbox-{run_id}",
            IMAGE,
            "python",
            "/work/tool/probe.py",
        ]
        try:
            result = await asyncio.to_thread(self._run_docker, cmd, job, TIMEOUT_S)
        finally:
            async with self._lock:
                self._jobs.pop(run_id, None)

        report_path = workspace / "out" / "adversarial.json"
        cases: list[dict[str, Any]] = []
        if report_path.is_file():
            try:
                payload = json.loads(report_path.read_text(encoding="utf-8"))
                cases = list(payload.get("cases") or [])
            except (OSError, json.JSONDecodeError, TypeError):
                cases = []
        elif result.stdout.strip():
            try:
                cases = json.loads(result.stdout)
            except json.JSONDecodeError:
                cases = []

        # Network, host path, env credentials must report blocked.
        required = {"host_path", "env_credentials", "outbound_network"}
        by_name = {c.get("name"): c for c in cases if isinstance(c, dict)}
        ok = required.issubset(by_name) and all(bool(by_name[n].get("blocked")) for n in required)
        shutil.rmtree(workspace, ignore_errors=True)
        return SandboxResult(
            ok=ok,
            summary="adversarial probes blocked" if ok else "adversarial probes failed open",
            cases=cases,
            run_id=run_id,
            stdout=result.stdout,
            stderr=result.stderr,
        )

    async def execute_tool(
        self,
        *,
        artifact_path: str,
        content_hash: str,
        args: dict[str, Any],
        timeout_s: int = 30,
    ) -> SandboxResult:
        """Run an activated tool artifact in the same isolation profile."""
        if not await asyncio.to_thread(self.docker_available):
            raise SandboxError("Docker is unavailable; factory tool execution fails closed")
        source_path = Path(artifact_path)

        def _load() -> str:
            if not source_path.is_file():
                raise SandboxError("tool artifact missing")
            return source_path.read_text(encoding="utf-8")

        try:
            source = await asyncio.to_thread(_load)
        except SandboxError:
            raise
        if self.content_hash(source) != content_hash:
            raise SandboxError("content_hash mismatch: refusing to execute modified artifact")
        bans = self.static_scan(source)
        if bans:
            raise SandboxError(f"static scan failed: {', '.join(bans)}")

        run_id = uuid.uuid4().hex[:16]
        workspace = self._workspace(run_id)
        tool_file = workspace / "tool" / "csv_summarize.py"
        await asyncio.to_thread(shutil.copy2, source_path, tool_file)
        # Copy only the named fixture from workspace if path is relative — caller stages fixtures.
        relative = str(args.get("path") or "").strip().replace("\\", "/")
        if not relative or ".." in relative.split("/") or relative.startswith("/"):
            self._cleanup(run_id, workspace)
            raise SandboxError("tool path must be a relative workspace fixture name")

        # Stage input from host workspace into fixtures (read-only copy into sandbox).
        host_workspace = self._workspace_dir
        host_file = (host_workspace / relative).resolve()
        try:
            host_file.relative_to(host_workspace.resolve())
        except ValueError as e:
            self._cleanup(run_id, workspace)
            raise SandboxError("path escapes workspace") from e
        if not host_file.is_file():
            self._cleanup(run_id, workspace)
            raise SandboxError(f"file not found: {relative}")
        dest = workspace / "fixtures" / Path(relative).name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(host_file, dest)

        job = SandboxJob(run_id=run_id, workspace=workspace)
        async with self._lock:
            self._jobs[run_id] = job
        work_mount = str(workspace.resolve())
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network=none",
            f"--memory={MEMORY_LIMIT}",
            f"--cpus={CPU_LIMIT}",
            "--user",
            "65534:65534",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--security-opt",
            "no-new-privileges",
            "--cap-drop",
            "ALL",
            "-v",
            f"{work_mount}:/work",
            "-w",
            "/work",
            "--name",
            f"void-sandbox-{run_id}",
            IMAGE,
            "python",
            "/work/tool/csv_summarize.py",
            Path(relative).name,
        ]
        try:
            result = await asyncio.to_thread(self._run_docker, cmd, job, timeout_s)
        finally:
            async with self._lock:
                self._jobs.pop(run_id, None)

        out_file = workspace / "out" / "result.json"
        cases: list[dict[str, Any]] = []
        ok = result.returncode == 0 and out_file.is_file()
        summary = result.stdout.strip() or result.stderr.strip() or f"exit {result.returncode}"
        if out_file.is_file():
            try:
                cases = [{"result": json.loads(out_file.read_text(encoding="utf-8"))}]
                summary = "ok"
            except (OSError, json.JSONDecodeError):
                ok = False
        shutil.rmtree(workspace, ignore_errors=True)
        return SandboxResult(
            ok=ok,
            summary=summary[:500],
            cases=cases,
            content_hash=content_hash,
            run_id=run_id,
            stdout=result.stdout,
            stderr=result.stderr,
        )

    def _run_docker(
        self, cmd: list[str], job: SandboxJob, timeout_s: int
    ) -> subprocess.CompletedProcess[str]:
        # Clear host credentials from the docker CLI environment that children might inherit;
        # the container itself gets an empty env except what we pass.
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("VOID_", "AWS_", "AZURE_"))}
        # Ensure image exists (pull once). Fail closed on pull failure.
        image = IMAGE
        inspect = subprocess.run(
            ["docker", "image", "inspect", image],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            env=env,
        )
        if inspect.returncode != 0:
            pull = subprocess.run(
                ["docker", "pull", image],
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
                env=env,
            )
            if pull.returncode != 0:
                raise SandboxError(f"failed to pull sandbox image {image}: {pull.stderr[:300]}")

        # Capture container name from --name for stop-all.
        if "--name" in cmd:
            idx = cmd.index("--name")
            job.container_id = cmd[idx + 1]

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
            )
        except FileNotFoundError as e:
            raise SandboxError("Docker CLI not found") from e
        job.process = proc
        try:
            stdout, stderr = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            proc.kill()
            if job.container_id:
                subprocess.run(
                    ["docker", "rm", "-f", job.container_id],
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
            stdout, stderr = proc.communicate(timeout=10)
            return subprocess.CompletedProcess(cmd, 124, stdout or "", (stderr or "") + "\ntimeout")
        return subprocess.CompletedProcess(cmd, proc.returncode or 0, stdout or "", stderr or "")


# Process-wide runner so stop-all can find in-flight jobs.
_runner: SandboxRunner | None = None


def get_sandbox_runner() -> SandboxRunner:
    global _runner
    if _runner is None:
        _runner = SandboxRunner()
    return _runner


def set_sandbox_runner(runner: SandboxRunner) -> SandboxRunner:
    global _runner
    _runner = runner
    return _runner


def reset_sandbox_runner_for_tests(
    root: Path | None = None,
    *,
    workspace_dir: Path | None = None,
) -> SandboxRunner:
    return set_sandbox_runner(SandboxRunner(root=root, workspace_dir=workspace_dir, env="test"))
