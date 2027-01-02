"""What a command from the chat may not do, whatever a model was talked into.

A web page, a picture or a text on the screen can try to give the model orders. These rules stand between its
command and the PC. They look for known ways, so they are a net and not a wall: SECURITY.md says what is left.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_DESTROY = re.compile(
    r"\b(remove-item|rmdir|\brd\b|\bdel\b|erase|\brm\b|ri\b|format-volume|clear-disk|"
    r"drop\s+(database|schema|table)|truncate(\s+table)?|delete\s+from|"
    r"shutil\.rmtree|os\.remove|os\.unlink|\.unlink\(|"
    r"docker\s+(rm|rmi|volume\s+rm|compose\s+down)|dropdb|pg_drop)\b",
    re.I,
)
_SCHEMA = re.compile(
    r"\b(drop\s+database|drop\s+schema|alter\s+system|drop\s+owned)\b",
    re.I,
)
# The updater replaces the program, so only the buttons in the window start it (void/updates.py).
_UPDATER = re.compile(r"\\void\\update\b|\bvoid-setup-\d|\bvoid_update_page\b", re.I)
_SECRET = re.compile(r"\b(db-password|void\.secrets|void_db_password|sign_release|signing-key)\b", re.I)


# Saved passwords and keys of the owner. Nothing that V.O.I.D. does for its owner needs them.
_PASSWORDS = re.compile(
    r"user data\b[^\n]{0,120}\b(login data|web data)\b|\\login data\b|\\(network\\)?cookies\b|\bcookies\.sqlite\b|"
    r"\bkey4\.db\b|\blogins\.json\b|\bvaultcmd\b|\bcmdkey\b|\bcred(read|enumerate)[aw]?\b|\bget-storedcredential\b|"
    r"\bpasswordvault\b|\bkeyring\.get_|\bcryptunprotectdata\b|protecteddata\]?::unprotect|\\\.ssh\\id_|"
    r"\\\.aws\\credentials|\blsass\b|\bsekurlsa\b|\bmimikatz\b|\bntds\.dit\b|"
    r"\breg(\.exe)?\s+save\s+\S*\\(sam|security|system)\b",
    re.I,
)
_PROTECTION = re.compile(
    r"\b(set|add)-mppreference\b|\bdisablerealtimemonitoring\b|\bset-netfirewallprofile\b[^\n;]*\bfalse\b|"
    r"\bnetsh\s+(advfirewall|firewall)\b[^\n;]*\b(off|disable)\b|\benablelua\b|\bbcdedit\b|"
    r"\bset-executionpolicy\b(?![^\n;]*-scope\s+process)|\b(vssadmin|wbadmin)\s+delete\b|"
    r"\bwevtutil(\.exe)?\s+cl\b|\bclear-eventlog\b|\b(stop-service|sc(\.exe)?\s+(stop|config))\b[^\n;]*\b(windefend|mpssvc)\b",
    re.I,
)
# Code that hides what it is, or that comes from the internet and starts at once.
_NET = r"(downloadstring|downloaddata|invoke-webrequest|invoke-restmethod|\biwr\b|\birm\b|\bcurl\b|\bwget\b)"
_HIDDEN = re.compile(
    r"(^|\s)-e(nc|ncodedcommand|c)?\s+[\"']?[a-z0-9+/=]{40,}|"
    rf"\b(iex|invoke-expression)\b[\s\S]*{_NET}|{_NET}[\s\S]*\|\s*(iex|invoke-expression)\b|"
    r"\b(iex|invoke-expression)\b[^\n]*frombase64string|\bexec\([^\n]*(urlopen|requests\.|httpx\.|b64decode)|"
    r"\bmshta(\.exe)?\s+[\"']?(https?:|javascript:|vbscript:)|\bregsvr32\b[^\n]*https?:|\brundll32\b[^\n]*javascript:|"
    r"\bcertutil\b[^\n]*-urlcache\b|\bbitsadmin\b[^\n]*/transfer\b",
    re.I,
)
# Something that starts by itself from then on. Only when the owner speaks of that.
_AUTOSTART = re.compile(
    r"\bschtasks(\.exe)?\b[^\n]*[/\\]create\b|\bregister-scheduledtask\b|\bnew-service\b|\bsc(\.exe)?\s+create\b|"
    r"\b(set-itemproperty|new-itemproperty|reg(\.exe)?\s+add|setvalueex)\b[^\n]*currentversion\\+run|"
    r"(copy-item|move-item|new-item|set-content|out-file|createshortcut)[^\n]*(programs\\startup\b|shell:startup)|"
    r"\b__eventfilter\b",
    re.I,
)
_ABOUT_AUTOSTART = re.compile(
    r"\b(start\s*-?up|auto-?\s?start|starts?\s+(with|when|at|by\s+itself|automatically)|boots?|log\s*(in|on)|sign\s*in|"
    r"schedul\w*|every\s+\w+|daily|weekly|hourly|nightly|services?|scheduled\s+tasks?|automatically|remind\w*)\b",
    re.I,
)
# Something that leaves the PC.
_SENDS = re.compile(
    r"-method\s+[\"']?(post|put|patch)\b|\s-infile\b|"
    r"\bcurl(\.exe)?\b[^\n;|]*\s(-d|--data[\w-]*|-F|--form[\w-]*|-T|--upload-file)\b|"
    r"\b(requests|httpx)\.(post|put|patch)\(|\.upload(file|data|string)(async)?\(|\burlopen\([^\n]*data\s*=|"
    r"\bsend-mailmessage\b|\bsmtplib\b|\bftplib\b|\b(scp|sftp|ftp)(\.exe)?\s|\bsocket\.(socket|create_connection)\(|"
    r"\bnet\.sockets\b|\bstart-bitstransfer\b[^\n]*upload",
    re.I,
)
_ABOUT_SENDING = re.compile(
    r"\b(send|sends|sending|upload\w*|post|posts|posting|publish\w*|share|submit\w*|e-?mail\w*|ftp|webhooks?|apis?|sockets?|"
    r"servers?|sync\w*|deploy\w*)\b",
    re.I,
)


def _protected_roots() -> list[Path]:
    data = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "VOID"
    repo = Path(__file__).resolve().parents[2]
    return [data, repo]


def _mentions_protected(text: str) -> bool:
    lowered = text.casefold().replace("/", "\\")
    markers = [
        "appdata\\local\\void",
        "localappdata\\void",
        "$env:localappdata\\void",
        "\\void\\migrations",
        "void-postgres",
        "void_postgres",
    ]
    for root in _protected_roots():
        markers.append(str(root).casefold().replace("/", "\\"))
    return any(marker and marker in lowered for marker in markers)


def refuse_if_unsafe(text: str, *, owner: str = "", read_others: bool = False) -> None:
    """Raises ValueError with the reason. `owner`: the owner's own words. `read_others`: whether this reply has read
    what somebody else wrote, such as a web page or the screen."""
    body = text or ""
    path = body.replace("/", "\\")
    if _PASSWORDS.search(path):
        raise ValueError("that command would read saved passwords or keys, so it was not run")
    if _PROTECTION.search(body):
        raise ValueError("that command would weaken the protection of Windows, so it was not run")
    if _HIDDEN.search(body):
        raise ValueError(
            "code that hides what it is, or that is started right from the internet, is not run. "
            "Use download_file, and say in plain code what is to be done"
        )
    if _AUTOSTART.search(path) and not _ABOUT_AUTOSTART.search(owner):
        raise ValueError("nothing is made to start by itself unless the owner asked for that")
    if read_others and _SENDS.search(body) and not _ABOUT_SENDING.search(owner):
        raise ValueError(
            "nothing is sent out in a reply that has read web pages or the screen, unless the owner asked for that"
        )
    if _SECRET.search(body):
        raise ValueError("that command would read VOID's own secrets, so it was not run")
    if _UPDATER.search(path) or ("update.ps1" in body.casefold() and _mentions_protected(body)):
        raise ValueError("VOID is updated with the buttons in its window, not by a command")
    if _SCHEMA.search(body):
        raise ValueError("VOID cannot delete or rewrite its own database")
    if _mentions_protected(body) and _DESTROY.search(body):
        raise ValueError(
            "VOID cannot delete or rewrite its own database or program files. "
            "That needs a separate admin confirmation."
        )
    if _mentions_protected(body) and re.search(
        r"\b(set-content|add-content|out-file|move-item|rename-item|ni\b|new-item|"
        r"open\([^)]*['\"]w|write_text|write_bytes)\b",
        body,
        re.I,
    ):
        raise ValueError(
            "VOID cannot rewrite its own database or program files from a chat command. "
            "That needs a separate admin confirmation."
        )
