"""Secrets live in Windows Credential Manager (via keyring), never in files, logs or the renderer.

CLI for scripts: python -m void.secrets ensure|get <name>
`ensure` creates a random value if missing and prints nothing; `get` prints the value to stdout
for the calling script to pass straight into a child process environment.
"""

from __future__ import annotations

import secrets
import sys
from typing import Literal

import keyring

SERVICE = "VOID"
SecretName = Literal["db-password", "openclaw-gateway-token"]
NAMES: tuple[SecretName, ...] = ("db-password", "openclaw-gateway-token")


class SecretMissingError(RuntimeError):
    pass


def get_secret(name: SecretName) -> str:
    value = keyring.get_password(SERVICE, name)
    if not value:
        raise SecretMissingError(
            f"Secret {name!r} is not in Windows Credential Manager; run scripts/setup.ps1"
        )
    return value


def ensure_secret(name: SecretName) -> str:
    value = keyring.get_password(SERVICE, name)
    if not value:
        value = secrets.token_hex(32)
        keyring.set_password(SERVICE, name, value)
    return value


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("ensure", "get") or argv[1] not in NAMES:
        print(f"usage: python -m void.secrets ensure|get {'|'.join(NAMES)}", file=sys.stderr)
        return 2
    action, name = argv[0], argv[1]
    try:
        if action == "ensure":
            ensure_secret(name)
        else:
            sys.stdout.write(get_secret(name))
    except SecretMissingError as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
