"""Starts and stops the pinned OpenClaw gateway as a VOID-owned child process."""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import IO

from void.runtime.base import RuntimeUnavailable
from void.runtime.openclaw import OpenClawRuntime
from void.runtime.openclaw_config import TOKEN_ENV, write_config
from void.settings import Settings
from void.winjob import CREATE_SUSPENDED, KillOnCloseJob


class GatewaySupervisor:
    def __init__(self, settings: Settings, token: str) -> None:
        self._settings = settings
        self._token = token
        self._proc: subprocess.Popen[bytes] | None = None
        self._log: IO[bytes] | None = None
        # Kill-on-close: if the API dies without running shutdown, Windows still ends the gateway tree.
        self._job: KillOnCloseJob | None = None

    @property
    def entrypoint(self) -> Path:
        return self._settings.openclaw_install_dir / "node_modules" / "openclaw" / "openclaw.mjs"

    @property
    def log_path(self) -> Path:
        return self._settings.log_dir / "openclaw-gateway.log"

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _env(self) -> dict[str, str]:
        keep = (
            "SYSTEMROOT",
            "SYSTEMDRIVE",
            "PROGRAMDATA",
            "ALLUSERSPROFILE",
            "WINDIR",
            "PATH",
            "PATHEXT",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "HOMEDRIVE",
            "HOMEPATH",
            "COMSPEC",
            "NUMBER_OF_PROCESSORS",
            "PROCESSOR_ARCHITECTURE",
        )
        env = {k: v for k in keep if (v := os.environ.get(k)) is not None}
        env.update(
            {
                TOKEN_ENV: self._token,
                "OPENCLAW_STATE_DIR": str(self._settings.openclaw_state_dir),
                "OPENCLAW_CONFIG_PATH": str(self._settings.openclaw_config_path),
                "OPENCLAW_DISABLE_BONJOUR": "1",
                "OPENCLAW_SKIP_CHANNELS": "1",
                "OPENCLAW_NO_RESPAWN": "1",
                "OPENCLAW_EXEC_SHELL_SNAPSHOT": "0",
                "OPENCLAW_NO_AUTO_UPDATE": "1",
                "NO_COLOR": "1",
            }
        )
        return env

    def start(self) -> None:
        if self.running:
            return
        node = shutil.which("node")
        if node is None:
            raise RuntimeUnavailable("node is not on PATH; run scripts/setup.ps1")
        if not self.entrypoint.is_file():
            raise RuntimeUnavailable("OpenClaw is not installed in runtime/openclaw; run scripts/setup.ps1")
        if _port_in_use(self._settings.openclaw_port):
            raise RuntimeUnavailable(
                f"port {self._settings.openclaw_port} is already in use; stop the other gateway first"
            )
        write_config(self._settings)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log = self.log_path.open("ab")
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP | CREATE_SUSPENDED
        if self._job is None:
            self._job = KillOnCloseJob()
        self._proc = subprocess.Popen(  # noqa: S603
            [node, str(self.entrypoint), "gateway", "run"],
            cwd=self._settings.openclaw_workspace_dir,
            env=self._env(),
            stdin=subprocess.DEVNULL,
            stdout=self._log,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        try:
            self._job.assign_and_resume(self._proc)
        except OSError:
            self._proc.kill()
            raise

    async def wait_ready(self, runtime: OpenClawRuntime) -> None:
        """Poll until the agent runtime serves; the HTTP listener opens earlier and answers 503/400 meanwhile."""
        deadline = time.monotonic() + self._settings.openclaw_start_timeout_s
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                code = self._proc.returncode
                hint = " (invalid config)" if code == 78 else ""
                raise RuntimeUnavailable(
                    f"OpenClaw gateway exited with code {code}{hint}; see {self.log_path}"
                )
            if (await runtime.health()).status == "ok":
                return
            await asyncio.sleep(1.0)
        raise RuntimeUnavailable(
            f"OpenClaw gateway not ready after {self._settings.openclaw_start_timeout_s:.0f}s"
        )

    def stop(self, timeout_s: float = 10.0) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            if sys.platform == "win32":
                subprocess.run(  # noqa: S603
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],  # noqa: S607
                    capture_output=True,
                    check=False,
                )
            else:
                proc.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout_s)
        if self._job is not None:
            self._job.close()
            self._job = None
        if self._log is not None:
            self._log.close()
            self._log = None


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0
