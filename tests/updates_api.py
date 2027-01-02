"""The real API as in a copy that came with the setup program, without a Git folder. For the window test of updates.

It takes the key of that test for the one of V.O.I.D.
"""

from __future__ import annotations

import runpy

from void import updates
from void.signing import public_key

updates.Updates.from_git = property(lambda _self: False)  # type: ignore[assignment, method-assign]
updates.KEY = public_key(bytes(range(32)))

if __name__ == "__main__":
    runpy.run_module("services.api", run_name="__main__")
