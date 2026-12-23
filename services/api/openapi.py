"""Write the API's OpenAPI document: `python -m services.api.openapi <path>`. Used to generate TS contracts."""

from __future__ import annotations

import json
import secrets
import sys
from pathlib import Path

from services.api.app import create_app
from void.settings import RuntimeKind, Settings


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m services.api.openapi <output.json>", file=sys.stderr)
        return 2
    # The lifespan never runs here, so no database, runtime or real token is touched.
    app = create_app(
        Settings(runtime=RuntimeKind.FIXTURE),
        api_token=secrets.token_hex(32),
        db_password=secrets.token_hex(8),
    )
    doc = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
    Path(argv[0]).write_text(doc, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
