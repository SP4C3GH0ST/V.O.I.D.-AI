"""Which kind of app this is, so that a long Start menu can be looked through and allowed by kind.

By name first, then by where Windows keeps it. What fits nowhere is shown as "Other apps", never left out.
"""

from __future__ import annotations

import re

OTHER = "other"

_GROUPS: tuple[tuple[str, str, str, str], ...] = (
    (
        "browsers",
        "Browsers",
        "Chrome, Edge, Firefox and other web browsers.",
        r"(google )?chrome|chromium|microsoft edge|edge|(mozilla )?firefox|brave|opera( gx| browser)?|vivaldi|arc|"
        r"tor browser|duckduckgo|waterfox|librewolf|zen browser",
    ),
    (
        "games",
        "Games",
        "Game stores, launchers and games.",
        r"steam|epic games.*|ea( app|play)?|ea (app )?(updater|error reporter)|ubisoft.*|rockstar.*|"
        r"battle\.net|gog.*|"
        r"xbox.*|game ?bar|minecraft.*|roblox.*|riot.*|league of legends|valorant|itch.*|playnite|geforce now|"
        r"ppsspp.*|rpcs3|pcsx2.*|dolphin.*|retroarch.*|yuzu|ryujinx|cemu|solitaire.*|.*casual games",
    ),
    (
        "lifestyle",
        "Lifestyle apps",
        "Chat, music, films, news and assistants.",
        r"whatsapp.*|telegram.*|discord.*|signal|messenger.*|instagram|facebook|tiktok|snapchat|viber|wechat|line|"
        r"spotify.*|youtube.*|netflix|apple (tv|music)|itunes|prime video|disney\+?|hulu|plex.*|vlc.*|kodi|deezer|"
        r"tidal|soundcloud|amazon music|twitch|movies (&|and) tv|chatgpt.*|claude|copilot|gemini|perplexity|grok|"
        r"microsoft news|news|kindle|audible|pinterest|reddit|x|twitter|bluesky|threads",
    ),
    (
        "work",
        "Work and study",
        "Office, notes, meetings, mail and PDF.",
        r"word|excel|powerpoint|access|publisher|onenote.*|outlook.*|visio|project|microsoft 365.*|office.*|"
        r"libreoffice.*|openoffice.*|wps.*|microsoft teams.*|teams|slack|zoom.*|webex.*|skype.*|"
        r"google (meet|docs|drive|"
        r"sheets|slides)|notion.*|obsidian|evernote|logseq|todoist|trello|asana|microsoft to do|to do|"
        r"onedrive|dropbox|"
        r"adobe acrobat.*|acrobat.*|foxit.*|sumatra ?pdf|spreadsheet compare|database compare|power automate.*|"
        r"power bi.*|thunderbird|zotero|anki|grammarly.*|telemetry (log|dashboard) for office|office language.*",
    ),
    (
        "create",
        "Photo, video and music making",
        "Editors and studios for pictures, video, sound and 3D.",
        r"audacity|.*clipchamp|obs( studio)?.*|davinci.*|adobe (photoshop|premiere|after effects|"
        r"illustrator|lightroom|"
        r"audition|indesign|creative cloud).*|photoshop.*|premiere.*|lightroom.*|illustrator.*|capcut|canva|figma.*|"
        r"blender.*|gimp.*|inkscape.*|krita.*|paint\.net|musehub|musescore.*|fl studio.*|ableton.*|reaper.*|cubase.*|"
        r"handbrake|kdenlive.*|shotcut.*|comfy.*|unity.*|unreal.*|autodesk.*|fusion.*|sketchup.*|"
        r"freecad.*|affinity.*",
    ),
    (
        "code",
        "Developer tools",
        "Editors, terminals for coding, databases and containers.",
        r"visual studio.*|cursor|windsurf.*|zed|sublime.*|notepad\+\+|jetbrains.*|intellij.*|pycharm.*|"
        r"webstorm.*|rider.*|"
        r"clion.*|android studio.*|eclipse.*|arduino.*|git\b.*|github.*|gitkraken|sourcetree|docker.*|"
        r"postman|insomnia|"
        r"node\.?js.*|install additional tools for node.*|python.*|idle \(python.*|pydoc.*|anaconda.*|jupyter.*|"
        r"pgadmin.*|sql shell.*|dbeaver|mysql.*|mongodb.*|application stack builder|reload configuration|"
        r"wsl.*|ubuntu.*|"
        r"debian.*|dev home|filezilla.*|winscp|putty.*|ollama|lm studio|raspberry pi.*|wireshark|developer .*",
    ),
    (
        "everyday",
        "Everyday apps",
        "Notepad, Calculator, Photos, File Explorer, Settings and other small Windows apps.",
        r"notepad|calculator|paint( 3d)?|photos|snipping tool|snip.*|file explorer|settings|clock|"
        r"alarms.*|sticky notes.*|"
        r"wordpad|camera|calendar|mail|maps|weather|(windows )?media player.*|sound recorder|"
        r"voice recorder|phone link|"
        r"microsoft store|people|tips|get (help|started)|feedback hub|click to do|3d viewer|winzip|winrar|7-?zip.*|"
        r"windows backup",
    ),
    (
        "access",
        "Accessibility",
        "Magnifier, Narrator, on-screen keyboard, captions and voice access.",
        r"magnifier|narrator|on-screen keyboard|live captions|voice access|speech recognition|steps recorder",
    ),
    (
        "devices",
        "Devices and looks",
        "Keyboard, mouse, light and graphics tools, wallpapers and taskbars.",
        r"nvidia.*|amd .*|radeon.*|intel.*graphics.*|realtek.*|lghub|logi.*|razer.*|corsair.*|icue|steelseries.*|"
        r"hyperx.*|armoury.*|msi (center|afterburner)|nzxt.*|signalrgb|openrgb|macro ?deck.*|stream ?deck.*|elgato.*|"
        r".*wallpaper.*|translucenttb|taskbar.*|yasb|rainmeter|powertoys.*|windows hdr calibration|voicemeeter.*|"
        r"nahimic|dolby.*|dts.*",
    ),
    (
        "system",
        "Windows tools",
        "Control Panel, terminals, disk, network and administration tools. Allow these with care.",
        r"control panel|terminal|command prompt|windows powershell.*|powershell.*|task (manager|"
        r"scheduler)|run|services|"
        r"registry editor|resource monitor|performance monitor|event viewer|component services|computer management|"
        r"local security policy|system (configuration|information)|disk cleanup|defragment.*|recovery drive|"
        r"windows (memory diagnostic|security|tools|defender.*|update|sandbox)|remote desktop.*|quick assist|"
        r"print management|iscsi.*|odbc.*|hyper-v.*|character map|app recovery|.*(vpn|proxy).*|tailscale|"
        r"device manager|group policy.*",
    ),
)
_ORDER = (
    "everyday",
    "lifestyle",
    "browsers",
    "work",
    "create",
    "games",
    "code",
    "devices",
    "access",
    "system",
)
_BY_NAME = tuple((key, re.compile(rf"(?:{names})", re.IGNORECASE)) for key, _, _, names in _GROUPS)
# Where Windows keeps an app, when its name says nothing. The ids are Windows' own for its System32 folders.
_BY_PLACE = (
    ("games", re.compile(r"steamapps|\\epic games\\|\\gog |\\riot games\\|\\ea games\\", re.IGNORECASE)),
    (
        "system",
        re.compile(
            r"^\{(1AC14E77-02E7-4E5D-B744-2EB1AE5198B7|D65231B0-B2F1-4857-A4CE-A8E7C6EA7D27)\}|"
            r"^Microsoft\.Windows\.|\.msc$",
            re.IGNORECASE,
        ),
    ),
)


def group_of(name: str, app_id: str = "") -> str:
    """The kind of app, as one of the ids in `groups()`."""
    plain = re.sub(r"\s+", " ", name).strip()
    for key, pattern in _BY_NAME:
        if pattern.fullmatch(plain):
            return key
    for key, pattern in _BY_PLACE:
        if pattern.search(app_id):
            return key
    # "WinZip PDF Express" belongs to WinZip.
    first = plain.split(" ")[0]
    if (
        len(first) >= 5
        and first != plain
        and first.lower() not in {"microsoft", "windows", "google", "configure"}
    ):
        return group_of(first)
    return OTHER


def groups() -> list[dict[str, str]]:
    """The kinds in the order they are shown."""
    named = {key: {"id": key, "label": label, "hint": hint} for key, label, hint, _ in _GROUPS}
    other = {"id": OTHER, "label": "Other apps", "hint": "Everything that fits no other group."}
    return [*(named[key] for key in _ORDER), other]
