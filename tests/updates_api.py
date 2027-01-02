"""The real API as in a copy that came with the setup program, without a Git folder. For the window test of updates."""

from __future__ import annotations

import runpy

from void.updates import Updates

Updates.from_git = property(lambda _self: False)  # type: ignore[assignment, method-assign]

if __name__ == "__main__":
    runpy.run_module("services.api", run_name="__main__")
