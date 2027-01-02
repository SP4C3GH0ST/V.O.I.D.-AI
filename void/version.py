"""Which version this is. scripts/package.ps1 and the updater read it, and a test compares the other places with it.

Major: 0 until every planned phase has passed its gate. Minor: the phase that is being built (docs/ROADMAP.md).
Patch: the number of the update, the H number in docs/PROGRESS.md.
"""

VERSION = "0.8.35"
