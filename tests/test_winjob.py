import subprocess
import sys
import time

import pytest

from void.winjob import CREATE_SUSPENDED, KillOnCloseJob

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows job objects")

GRANDCHILD = "import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); print(p.pid, flush=True); time.sleep(60)"  # noqa: E501


def _alive(pid: int) -> bool:
    out = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, check=False
    )
    return str(pid) in out.stdout


def test_closing_job_kills_process_tree() -> None:
    job = KillOnCloseJob()
    child = subprocess.Popen(
        [sys.executable, "-c", GRANDCHILD], stdout=subprocess.PIPE, creationflags=CREATE_SUSPENDED
    )
    job.assign_and_resume(child)
    assert child.stdout is not None
    grandchild = int(child.stdout.readline())
    assert _alive(child.pid) and _alive(grandchild)
    job.close()
    child.wait(10)
    deadline = time.monotonic() + 10
    while _alive(grandchild) and time.monotonic() < deadline:
        time.sleep(0.2)
    assert not _alive(grandchild)
