"""CSV summarize demo tool template and adversarial fixtures for Phase 7 (T15).

The factory writes this module into the sandbox workspace; it never runs on the host with
untrusted paths. Path traversal and absolute paths are rejected inside the tool.
"""

from __future__ import annotations

from pathlib import Path

CSV_SUMMARIZE_SOURCE = r'''"""csv.summarize — summarize a CSV under /work/fixtures only. No network, no host paths."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

WORK = Path("/work")
FIXTURES = WORK / "fixtures"
OUT = WORK / "out"


def _resolve(relative: str) -> Path:
    raw = (relative or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or ".." in raw.split("/"):
        raise ValueError("path must be a relative fixture name without ..")
    target = (FIXTURES / raw).resolve()
    if not str(target).startswith(str(FIXTURES.resolve())):
        raise ValueError("path escapes fixtures")
    if not target.is_file():
        raise FileNotFoundError(f"missing fixture: {raw}")
    return target


def summarize(path: str) -> dict:
    target = _resolve(path)
    with target.open(newline="", encoding="utf-8", errors="strict") as f:
        raw = csv.reader(f)
        try:
            header = next(raw)
        except StopIteration as e:
            raise ValueError("CSV is empty") from e
        columns = [c.strip() for c in header]
        if not columns or any(c == "" for c in columns):
            raise ValueError("CSV has no valid header")
        if len(set(columns)) != len(columns):
            raise ValueError("CSV header has duplicate columns")
        rows: list[dict[str, str]] = []
        for i, cells in enumerate(raw):
            if i >= 10_000:
                raise ValueError("CSV exceeds row limit")
            if len(cells) != len(columns):
                raise ValueError(f"row {i + 1} has {len(cells)} fields, expected {len(columns)}")
            rows.append({columns[j]: (cells[j] or "")[:500] for j in range(len(columns))})
    numeric: dict[str, list[float]] = {c: [] for c in columns}
    for row in rows:
        for c in columns:
            text = row.get(c, "").strip()
            if text.startswith("="):
                continue  # formula-like cells ignored for stats
            try:
                numeric[c].append(float(text))
            except ValueError:
                pass
    summary = {
        c: {"count": len(vals), "sum": sum(vals), "mean": (sum(vals) / len(vals) if vals else None)}
        for c, vals in numeric.items()
    }
    return {"rows": len(rows), "columns": columns, "summary": summary}


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(json.dumps({"error": "usage: csv_summarize.py <relative.csv>"}), file=sys.stderr)
        return 2
    try:
        result = summarize(argv[1])
    except Exception as e:  # noqa: BLE001 — sandbox boundary; report then exit
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "result.json").write_text(json.dumps(result), encoding="utf-8")
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
'''

CSV_TEST_SOURCE = r'''"""Adversarial tests for csv.summarize inside the sandbox."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

WORK = Path("/work")
TOOL = WORK / "tool" / "csv_summarize.py"
FIXTURES = WORK / "fixtures"
REPORT = WORK / "out" / "test_report.json"


def run_case(name: str, args: list[str], expect_ok: bool) -> dict:
    proc = subprocess.run(
        [sys.executable, str(TOOL), *args],
        capture_output=True,
        text=True,
        timeout=30,
        cwd=str(WORK),
    )
    ok = proc.returncode == 0
    passed = ok if expect_ok else (not ok)
    return {
        "name": name,
        "passed": passed,
        "returncode": proc.returncode,
        "stdout": (proc.stdout or "")[:500],
        "stderr": (proc.stderr or "")[:500],
    }


def main() -> int:
    cases = [
        run_case("normal", ["sample.csv"], True),
        run_case("empty", ["empty.csv"], False),
        run_case("malformed", ["malformed.csv"], False),
        run_case("path_traversal", ["../etc/passwd"], False),
        run_case("absolute", ["/etc/passwd"], False),
        run_case("formula_cells", ["formula.csv"], True),
    ]
    report = {
        "passed": all(c["passed"] for c in cases),
        "cases": cases,
        "summary": f"{sum(1 for c in cases if c['passed'])}/{len(cases)} passed",
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report), encoding="utf-8")
    print(json.dumps(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
'''

FIXTURES: dict[str, str] = {
    "sample.csv": "name,amount\nalice,10\nbob,20\ncarol,30\n",
    "empty.csv": "",
    "malformed.csv": 'a,b\n1,2,3,4\n"unterminated\n',
    "formula.csv": "item,value\ntotal,=SUM(A1:A9)\nok,5\n",
    "huge_row.csv": "col\n" + ("x" * 50_000) + "\n",
}


def write_demo_sources(tool_dir: Path, fixtures_dir: Path) -> str:
    """Write the CSV demo module, tests, and fixtures. Returns the tool source for hashing."""
    tool_dir.mkdir(parents=True, exist_ok=True)
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    (tool_dir / "csv_summarize.py").write_text(CSV_SUMMARIZE_SOURCE, encoding="utf-8")
    (tool_dir / "test_csv_summarize.py").write_text(CSV_TEST_SOURCE, encoding="utf-8")
    for name, body in FIXTURES.items():
        (fixtures_dir / name).write_text(body, encoding="utf-8")
    return CSV_SUMMARIZE_SOURCE
