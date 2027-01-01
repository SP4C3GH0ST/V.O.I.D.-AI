"""Runs one personal script, in a process of its own that V.O.I.D. starts and ends. Standard library only.

The source comes in on stdin and the result goes out on stdout. The script gets plain values to work with and nothing
that leads to files, programs or the network. `scripts.scan` has looked at it before.
"""

from __future__ import annotations

import builtins
import importlib
import json
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

MODULES = frozenset({"json", "re", "math", "datetime", "statistics", "typing"})
_EVALUATES = frozenset({"get_type_hints", "ForwardRef"})
"""Parts of `typing` that run text as code."""
_PLAIN = (
    "abs all any bool chr dict divmod enumerate filter float frozenset int isinstance len list map max min ord pow "
    "range repr reversed round set slice sorted str sum tuple zip "
    "ArithmeticError Exception IndexError KeyError LookupError TypeError ValueError ZeroDivisionError"
).split()


def _only_its_functions(name: str) -> SimpleNamespace:
    """What a module offers, without the modules it uses itself: `json.codecs` leads to `open`."""
    module = importlib.import_module(name)
    return SimpleNamespace(
        **{
            k: v
            for k, v in vars(module).items()
            if not k.startswith("_") and k not in _EVALUATES and not isinstance(v, ModuleType)
        }
    )


def _import(
    name: str, _globals: Any = None, _locals: Any = None, _from: Any = (), level: int = 0
) -> SimpleNamespace:
    if level or name not in MODULES:
        raise ImportError(f"personal scripts cannot import {name}")
    return _only_its_functions(name)


def _say(*words: object, **_kw: object) -> None:
    """Printing must not get between the result and V.O.I.D."""
    sys.stderr.write(" ".join(map(str, words)) + "\n")


def run(source: str) -> str:
    offered: dict[str, Any] = {name: getattr(builtins, name) for name in _PLAIN}
    offered |= {"__import__": _import, "print": _say, "True": True, "False": False, "None": None}
    offered |= {"json": _only_its_functions("json"), "re": _only_its_functions("re")}
    # One room for everything, so a function in the script finds the other names of the script.
    room: dict[str, Any] = {"__builtins__": offered, "__name__": "personal_script"}
    exec(compile(source, "personal_script.py", "exec"), room)  # noqa: S102 - scanned, and alone in its process
    return str(room.get("RESULT", room.get("result", "done")))[:2000]


if __name__ == "__main__":
    try:
        answer = {"result": run(sys.stdin.read())}
    except Exception as e:
        answer = {"error": type(e).__name__}
    sys.stdout.write(json.dumps(answer))
