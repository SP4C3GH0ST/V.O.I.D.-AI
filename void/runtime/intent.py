"""Map the owner's words to the tools VOID should use this turn.

Chat is the control plane: memory, projects, agents, workflows, search, files, and apps are all
reachable from any message — not only from tab UIs or a few hard-coded phrases.
"""

from __future__ import annotations

import re

from void.personal.profile import lighting_app, names_own_app, tile_app

_RUN_NOW = re.compile(
    r"\b(right now|next step|run (it|now|this|them)|start (it|now)|activate(?: and run)?|do it now|"
    r"right here|in (the )?chat)\b",
    re.I,
)
_AGENTS = re.compile(
    r"\b(agents?|agentic|agentec|propose agents?|researcher|writer|reviewer|trio)\b",
    re.I,
)
_PROJECTS = re.compile(
    r"\b(projects?|workflows?|pipeline|multi[- ]?step|research (plan|project)|brief on|workflow)\b",
    re.I,
)
_MEMORY = re.compile(
    r"\b(remember|save (this|that|it)|note (that|this) for later|keep in mind|what do you recall|"
    r"what do you remember|list memories|in memory|routine|every (morning|day|week)|workflow habit|"
    r"update memory|that('?s| is) wrong|that('?s| is) not (right|what|correct)|not what i (asked|wanted|said)|"
    r"incorrect|you got (it |that )?wrong|learn (this|that)|from now on|"
    r"address me( as)?|refer to me as|my name('?s| is)|call me (?!(later|back|when|if|at|on|in|a|an|the|crazy)\b))\b",
    re.I,
)
_FORGET = re.compile(
    r"\b(forget|delete|remove|erase)\b.{0,60}\b(memor(y|ies)|remember|taught|told you|saved)\b|"
    r"\b(forget|unlearn)\s+(that\s+(i|my|we|the)|about|my)\b",
    re.I,
)
_LOCAL_PC = re.compile(
    r"\b(lighting|dynamic(\s+\w+){0,2}\s+themes?|music\s+sync|"
    r"\btile\b|warm\s+light|cool\s+light|"
    r"(summer|winter|autumn|spring)\s+theme|theme.{0,24}(summer|winter|autumn|spring))\b",
    re.I,
)


def wants_youtube_music(text: str) -> bool:
    return bool(re.search(r"\byoutube\s*music\b|\byt\s*music\b", text, re.I))


_SPEECH = re.compile(
    r"\b(misheard|mishear|you heard|i said|i meant|correction\s*:|speech (map|correction|lexicon)|"
    r"not what i said|heard (me )?wrong)\b",
    re.I,
)
_SEARCH = re.compile(
    r"\b(search|look up|find out|google|news|headlines?|what('?s| is) happening|latest on|"
    r"research|compare|versus|\bvs\.?\b)\b",
    re.I,
)
_FILES = re.compile(
    r"\b(spreadsheets?|excel|xlsx|charts?|word\s+docs?|documents?|docx|download(?:able)?|"
    r"artifact|make a (sheet|file|doc))\b",
    re.I,
)
_LIST = re.compile(
    r"\b(list|show|what are|which)\b.{0,40}\b(projects?|workflows?|agents?|memories)\b",
    re.I,
)
_REVEAL = re.compile(
    r"\b(show|reveal|open)\b.{0,40}\b(folder|explorer|directory)\b|\bin the folder\b",
    re.I,
)
_PC = re.compile(
    r"\b(notifications?|remote\s+desktop|rdp|mstsc|open\s+windows?|list\s+windows?|focus|bring\s+to\s+front|"
    r"running\s+apps?|what('?s| is)\s+open|screenshot|open\s+\w+|pc\s+spec|hardware|peripherals?|"
    r"inventory|full\s+assessment|cpu\b|gpu\b|ram\b|usb\s+devices?|monitors?)\b",
    re.I,
)
_BROWSER = re.compile(
    r"\b(chrome|youtu\.?be|google\s+search|search\s+on\s+(?:youtube|chrome|google)|"
    r"play\s+(a\s+)?(video|song|music|track)|"
    r"(?<!youtube\s)(?<!yt\s)\byoutube\b|open\s+(the\s+)?(browser|site|page|link)|any\s+video|"
    r"don'?t\s+see|do\s+not\s+see|no\s+video|not\s+playing|where\s+is\s+the\s+video|in\s+chrome)\b",
    re.I,
)


def is_local_pc_work(text: str) -> bool:
    """Lighting, tiles, and similar — work on this PC, never Chrome/YouTube."""
    return bool(_LOCAL_PC.search(text)) or names_own_app(text, "lighting", "tile_app")


_FORBID_OPEN = re.compile(
    r"\b(don'?t|do\s+not|never|no)\s+open\b|"
    r"\b(don'?t|do\s+not|never)\s+(launch|start|run)\b|"
    r"\b(right\s+here|entirely|only)\s+(in|inside)\s+(the\s+)?chat\b|"
    r"\bin\s+the\s+chat\b.{0,40}\b(not|don'?t|do\s+not)\s+open\b|"
    r"\b(without|no)\s+open(?:ing)?\s+(any\s+)?(app|application|program|window|notepad)\b",
    re.I,
)


def forbids_opening(text: str) -> bool:
    """True when the owner said keep it in chat — do not launch apps or Notepad."""
    return bool(_FORBID_OPEN.search(text))


def needs_browser_open(text: str) -> bool:
    """True when this turn must call open_website (play/open YouTube, Chrome, retry 'no video')."""
    if is_local_pc_work(text) or forbids_opening(text):
        return False
    # YouTube Music is browser_search/play on music.youtube.com — never a youtube.com/watch open.
    if re.search(r"\byoutube\s*music\b|\byt\s*music\b", text, re.I):
        return False
    # "search on the web for X" is in-chat research, not open a browser window.
    if re.search(r"\bsearch\s+on\s+(the\s+)?(web|internet)\b", text, re.I) and not re.search(
        r"\b(youtube|chrome|video|browser|watch)\b", text, re.I
    ):
        return False
    return bool(_BROWSER.search(text))


def wants_memory_write(text: str) -> bool:
    """Owner asked to store or correct a lasting fact (not just recall)."""
    if not _MEMORY.search(text):
        return False
    if re.search(r"\b(recall|remember what|what do you (recall|remember)|list memories)\b", text, re.I):
        return False
    return not _FORGET.search(text)


def run_now(text: str) -> bool:
    return bool(_RUN_NOW.search(text))


def tool_nudge(text: str, *, has_ops: bool) -> str | None:
    """Extra system note for this turn, or None when ordinary chat is enough."""
    notes: list[str] = []
    project = bool(_PROJECTS.search(text))
    search = bool(_SEARCH.search(text))
    files = bool(_FILES.search(text))

    if has_ops and _SPEECH.search(text):
        notes.append(
            "If they correct a mishearing, call `correct_speech` with `heard` (wrong) and `meant` (right). "
            "Use `list_speech_corrections` if they ask what speech VOID has learned."
        )
    if has_ops and _MEMORY.search(text) and not _FORGET.search(text):
        if re.search(r"\b(recall|remember what|what do you (recall|remember)|list memories)\b", text, re.I):
            notes.append(
                "Call `recall_memory` or `list_memories` before answering from memory — include routines."
            )
        elif re.search(r"\b(routine|every (morning|day|week)|habit|how i (like|usually))\b", text, re.I):
            notes.append("Call `remember_routine` with the workflow in one or two clear sentences.")
        else:
            notes.append("Call `remember` with the fact to store. Confirm briefly after it succeeds.")
    if has_ops and _FORGET.search(text):
        notes.append(
            "Call `forget_memory` with the words of the memory to remove. If several match, say which ones and ask."
        )
    if has_ops and _LIST.search(text):
        notes.append(
            "Use `list_projects`, `list_workflows`, `list_agents`, or `list_memories` as fits the ask — "
            "do not invent the list."
        )
    from void.runtime.pc_intent import is_peripheral_ask

    peripheral = is_peripheral_ask(text)
    if peripheral:
        notes.append(
            "This is basic PC control (brightness, sound, or microphone). Call `read_peripherals`, "
            "`set_brightness`, `set_volume`, `set_microphone`, or `revert_peripheral`. "
            "Name the one monitor. Do not create a research project or propose agents for this. "
            "Tell the owner in plain words what was read or changed, and that they can say revert."
        )
    wants_agents = (
        bool(
            re.search(
                r"\b(propose|create|make|start|set\s+up)\b.{0,40}\bagents?\b|\bagentic\b|\bagentec\b",
                text,
                re.I,
            )
        )
        and not peripheral
    )
    project = project and not peripheral
    if has_ops and wants_agents:
        notes.append(
            "Call `propose_agents` for the topic (or each side of a comparison), then `create_project` "
            "with guidelines that capture the full workflow the owner asked for."
        )
        if run_now(text):
            notes.append("Start it this turn: `activate_project` and `run_project`.")
    elif has_ops and project:
        notes.append(
            "Call `create_project` with their topic and guidelines. Use `list_workflows` / "
            "`list_projects` if they ask what exists."
        )
        if run_now(text):
            notes.append("They want it started now: `activate_project` and `run_project`.")
    if search and not is_local_pc_work(text):
        notes.append(
            "Use `web_search` and `news_search` (and `read_page` when snippets are thin) until the "
            "comparison or research question is covered. Answer from tool results; link sources. "
            "Keep research inside VOID — do not open Chrome unless they asked to open a page."
        )
    elif search and is_local_pc_work(text):
        own = " / ".join(name for name in (lighting_app(), tile_app()) if name) or "the app itself"
        notes.append(
            "If they asked to look something up, use `web_search` inside VOID only for advice, then do the "
            f"work on this PC ({own}). Never open Chrome or YouTube for lighting."
        )
    if files:
        notes.append(
            "Create the deliverables with `create_spreadsheet` and/or `create_document` using real "
            "content from the research. Chat Artifacts show Open / Folder / Expand — full drive paths "
            "are the downloadable locations. Never claim files exist until tools succeed."
        )
    if _REVEAL.search(text):
        notes.append("Call `reveal_file` for the latest file this turn, or ask which path if none.")
    if re.search(r"\byoutube\s*music\b|\byt\s*music\b", text, re.I):
        notes.append(
            "YouTube Music: open the YouTube Music app if installed, then `browser_search` + `browser_play` "
            "with site='music.youtube.com' only. Never open youtube.com/watch. Never invent playback."
        )
    elif _PC.search(text) or _BROWSER.search(text):
        notes.append(
            "Use PC tools as needed: `check_notifications` (read text when they ask who/what/tell me/yeah "
            "after a notification summary — never only recount counts), `list_windows` / `focus_window`, "
            "`open_app` / `open_website`, `open_remote_desktop`, `running_apps`, `pc_inventory`, "
            "`folder_size` (VOID or folder disk use), `take_screenshot`. Log what you did in the reply."
        )
    if _BROWSER.search(text) and not re.search(r"\byoutube\s*music\b|\byt\s*music\b", text, re.I):
        notes.append(
            "Browser work is mandatory this turn: you MUST call `open_website` before answering. "
            "For play/watch on YouTube (not YouTube Music): `web_search` for the topic, then `open_website` "
            "with a https://www.youtube.com/watch?v=... URL from those results. "
            "A /results page is not playback. Google: https://www.google.com/search?q=... . "
            "Do NOT call `open_app` for Chrome unless they said Chrome. "
            "Never say a video is playing — only that open_website verified the URL and a browser window. "
            "If approval is required, wait for Allow in chat."
        )
    if not notes:
        return None
    body = " ".join(notes)
    return (
        f"\n\n[VOID hub: Chat controls memory, projects, agents, workflows, search, files, and this PC. {body} "
        "Do the tools — do not only describe them. Drop any prior topic that does not match this ask.]"
    )
