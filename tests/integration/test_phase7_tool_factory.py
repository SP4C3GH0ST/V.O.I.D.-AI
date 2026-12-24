# ruff: noqa: F811
"""Phase 7 gates: T15-T18 tool factory/sandbox and T11 stop-all sandboxes."""

from __future__ import annotations

from typing import Any, cast

import httpx
import pytest

from tests.integration.test_api import Api, api  # noqa: F401
from void.tools.sandbox import SandboxRunner

pytestmark = pytest.mark.integration


def _docker_ok() -> bool:
    return SandboxRunner().docker_available()


requires_docker = pytest.mark.skipif(not _docker_ok(), reason="Docker required for Phase 7 sandbox gates")


@requires_docker
async def test_t15_propose_activate_execute_rollback(api: Api) -> None:
    # Longer timeout: first run may pull python:3.12-slim.
    long = httpx.Timeout(300.0)

    # Propose generates + tests in sandbox; draft cannot execute.
    r = await api.http.post(
        "/v1/tool-factory/proposals",
        json={
            "name": "csv.summarize",
            "description": "Summarize a CSV with row counts and numeric column stats.",
        },
        timeout=long,
    )
    assert r.status_code == 201, r.text
    body = cast(dict[str, Any], r.json())
    definition = body["definition"]
    report = body["report"]
    assert definition["status"] in ("draft", "failed")
    assert definition["content_hash"].startswith("sha256:")
    assert report is not None
    assert report["passed"] is True
    assert definition["status"] == "draft"
    tool_id = definition["id"]
    content_hash = definition["content_hash"]
    version = definition["version"]

    # Draft denied on execute (T15 / T17).
    denied = await api.http.post(
        "/v1/tool-factory/execute",
        json={"name": "csv.summarize", "args": {"path": "data/sample.csv"}},
    )
    assert denied.status_code == 403, denied.text

    # Activate binds to content_hash.
    bad_hash = await api.http.post(
        f"/v1/tool-factory/{tool_id}/activate",
        json={"content_hash": "sha256:deadbeef"},
    )
    assert bad_hash.status_code == 409, bad_hash.text

    active = await api.http.post(
        f"/v1/tool-factory/{tool_id}/activate",
        json={"content_hash": content_hash},
    )
    assert active.status_code == 200, active.text
    assert active.json()["status"] == "active"
    assert active.json()["approved_at"]

    # Put a CSV into the workspace used by the running API (not the process-global settings cache).
    ws = api.app.state.void.settings.workspace_dir
    sample = ws / "data" / "sample.csv"
    sample.parent.mkdir(parents=True, exist_ok=True)
    sample.write_text("name,amount\nalice,10\nbob,20\n", encoding="utf-8")

    executed = await api.http.post(
        "/v1/tool-factory/execute",
        json={"name": "csv.summarize", "args": {"path": "data/sample.csv"}},
        timeout=long,
    )
    assert executed.status_code == 200, executed.text
    result = executed.json()
    assert result["rows"] == 2
    assert "amount" in result["columns"]

    # Propose a second version, activate it, then rollback to the first.
    r2 = await api.http.post(
        "/v1/tool-factory/proposals",
        json={
            "name": "csv.summarize",
            "description": "Summarize a CSV with row counts and numeric column stats (v2).",
        },
        timeout=long,
    )
    assert r2.status_code == 201, r2.text
    v2 = r2.json()["definition"]
    assert v2["version"] == version + 1
    act2 = await api.http.post(
        f"/v1/tool-factory/{v2['id']}/activate",
        json={"content_hash": v2["content_hash"]},
    )
    assert act2.status_code == 200

    rolled = await api.http.post(
        "/v1/tool-factory/rollback",
        json={"name": "csv.summarize", "to_version": version},
    )
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["version"] == version
    assert rolled.json()["status"] == "active"

    # Skills draft may exist after a successful run.
    skills = await api.http.get("/v1/skills")
    assert skills.status_code == 200
    assert any(s["source_tool"] == "csv.summarize" for s in skills.json())


@requires_docker
async def test_t16_sandbox_blocks_host_network_credentials(api: Api) -> None:
    runner = api.app.state.void.tools_factory.sandbox
    result = await runner.run_adversarial_probes()
    assert result.ok, result.summary
    by_name = {c["name"]: c for c in result.cases}
    assert by_name["host_path"]["blocked"] is True
    assert by_name["env_credentials"]["blocked"] is True
    assert by_name["outbound_network"]["blocked"] is True


@requires_docker
async def test_t18_failed_sandbox_does_not_activate(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    from void.tools.sandbox import SandboxResult

    async def boom(**_kwargs: Any) -> SandboxResult:
        return SandboxResult(
            ok=False,
            summary="forced failure",
            cases=[{"name": "forced", "passed": False}],
            content_hash="sha256:" + ("a" * 64),
            artifact_path=None,
            run_id="testfail",
        )

    monkeypatch.setattr(
        api.app.state.void.tools_factory.sandbox,
        "run_csv_factory_tests",
        boom,
    )
    r = await api.http.post(
        "/v1/tool-factory/proposals",
        json={"name": "csv.summarize", "description": "Will fail sandbox tests on purpose."},
    )
    assert r.status_code == 201, r.text
    definition = r.json()["definition"]
    assert definition["status"] == "failed"
    activate = await api.http.post(f"/v1/tool-factory/{definition['id']}/activate")
    assert activate.status_code == 409, activate.text


@requires_docker
async def test_t11_stop_all_kills_sandbox_container(api: Api) -> None:
    import subprocess

    from void.tools.sandbox import SandboxJob

    runner = api.app.state.void.tools_factory.sandbox
    name = "void-sandbox-stop-test"
    subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
    created = subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--network=none",
            "--name",
            name,
            "python:3.12-slim",
            "python",
            "-c",
            "import time; time.sleep(120)",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert created.returncode == 0, created.stderr
    runner._jobs["stop-test-job"] = SandboxJob(run_id="stop-test-job", container_id=name)
    stop = await api.http.post("/v1/runs/stop-all")
    assert stop.status_code == 202, stop.text
    assert "stop-test-job" not in runner.active_jobs
    inspect = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", name],
        capture_output=True,
        text=True,
        check=False,
    )
    # Container should be gone (rm -f) or not running.
    assert inspect.returncode != 0 or inspect.stdout.strip() != "true"


async def test_invalid_proposals_rejected(api: Api) -> None:
    r = await api.http.post(
        "/v1/tool-factory/proposals",
        json={"name": "shell.exec", "description": "run shell"},
    )
    assert r.status_code == 400, r.text
