"""Signs a setup program, so that the V.O.I.D. of everybody else takes it as an update.

    .venv\\Scripts\\python.exe scripts\\sign_release.py dist\\VOID-Setup-1.2.3.exe

writes VOID-Setup-1.2.3.exe.sig beside it. Both go into the release on GitHub. The commit it was built from has to be
checked out, without changes. The secret key is in Windows Credential Manager of the PC that makes the releases, and
nowhere else. Without it nobody can make an update, not even the owner, so keep a copy:

    ... scripts\\sign_release.py --backup E:\\void-key.txt     a copy, for a USB stick that lies in a drawer
    ... scripts\\sign_release.py --restore E:\\void-key.txt    on a new PC
    ... scripts\\sign_release.py --new-key                    only once: its public half goes into void/updates.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import subprocess
import sys
from pathlib import Path

import keyring

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from void.signing import public_key, sign, statement, verify  # noqa: E402
from void.updates import KEY  # noqa: E402

SERVICE, NAME = "VOID release", "signing-key"


def _git(*words: str) -> str:
    command = ["git", *words]
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()  # noqa: S603


def _secret() -> bytes:
    kept = keyring.get_password(SERVICE, NAME)
    if not kept:
        raise SystemExit("The key is not on this PC. Bring it back with --restore <file>.")
    secret = bytes.fromhex(kept)
    if public_key(secret) != KEY:
        raise SystemExit("The key on this PC is not the one that V.O.I.D. knows (KEY in void/updates.py).")
    return secret


def _sign(setup: Path) -> None:
    named = re.fullmatch(r"VOID-Setup-(\d+\.\d+\.\d+)\.exe", setup.name)
    if named is None or not setup.is_file():
        raise SystemExit("Give the finished setup program, VOID-Setup-<version>.exe.")
    if _git("status", "--porcelain"):
        raise SystemExit(
            "There are changes that are not committed, so the setup program cannot be told from them."
        )
    secret, commit = _secret(), _git("rev-parse", "HEAD")
    sha256 = hashlib.sha256(setup.read_bytes()).hexdigest()
    text = statement(named[1], sha256, commit)
    signature = sign(secret, text)
    if not verify(KEY, text, signature):
        raise SystemExit("The signature does not hold.")
    seal = {"version": named[1], "sha256": sha256, "commit": commit, "signature": signature.hex()}
    target = setup.with_name(setup.name + ".sig")
    target.write_text(json.dumps(seal, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"signed: {target}\n  commit {commit}\n  sha256 {sha256}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Signs a setup program of V.O.I.D.")
    parser.add_argument("setup", nargs="?", type=Path)
    parser.add_argument("--backup", type=Path, metavar="FILE")
    parser.add_argument("--restore", type=Path, metavar="FILE")
    parser.add_argument("--new-key", action="store_true")
    given = parser.parse_args()
    if given.new_key:
        if keyring.get_password(SERVICE, NAME):
            raise SystemExit(
                "There is a key already. A new one would lock every installed V.O.I.D. out of updates."
            )
        secret = secrets.token_bytes(32)
        keyring.set_password(SERVICE, NAME, secret.hex())
        print(f"public half, for KEY in void/updates.py: {public_key(secret).hex()}")
    elif given.backup:
        with given.backup.open("x", encoding="utf-8") as out:
            out.write(
                f"{_secret().hex()}\n\nThe key that signs the releases of V.O.I.D. Keep it offline and to yourself.\n"
            )
        print(
            f"written: {given.backup}. Anybody who has this file can make updates, so do not leave it on a PC."
        )
    elif given.restore:
        words = given.restore.read_text(encoding="utf-8").split()
        if (
            not words
            or not re.fullmatch(r"[0-9a-f]{64}", words[0])
            or public_key(bytes.fromhex(words[0])) != KEY
        ):
            raise SystemExit("That file does not hold the key that V.O.I.D. knows.")
        keyring.set_password(SERVICE, NAME, words[0])
        print("The key is on this PC.")
    elif given.setup:
        _sign(given.setup)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
