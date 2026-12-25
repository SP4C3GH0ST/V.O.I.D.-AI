"""Map the owner's words to the tools VOID should use this turn.

Chat is the control plane: memory, projects, agents, workflows, search, files, and apps are all
reachable from any message — not only from tab UIs or a few hard-coded phrases.
"""

from __future__ import annotations

import re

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
    r"what do you remember|list memories|in memory|routine|every (morning|day|week)|workflow habit)\b",
    re.I,
)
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
    r"running\s+apps?|what('?s| is)\s+open|screenshot|open\s+\w+)\b",
    re.I,
)
_BROWSER = re.compile(
    r"\b(chrome|youtube|youtu\.?be|google\s+search|search\s+(on|for)|play\s+(a\s+)?(video|song|music|track)|"
    r"youtube\s+music|open\s+(the\s+)?(browser|site|page|link)|any\s+video|"
    r"don'?t\s+see|do\s+not\s+see|no\s+video|not\s+playing|where\s+is\s+the\s+video|in\s+chrome)\b",
    re.I,
)


def needs_browser_open(text: str) -> bool:
    """True when this turn must call open_website (play/open YouTube, Chrome, retry 'no video')."""
    return bool(_BROWSER.search(text))


def run_now(text: str) -> bool:
    return bool(_RUN_NOW.search(text))


def tool_nudge(text: str, *, has_ops: bool) -> str | None:
    """Extra system note for this turn, or None when ordinary chat is enough."""
    notes: list[str] = []
    agentic = bool(_AGENTS.search(text))
    project = bool(_PROJECTS.search(text))
    search = bool(_SEARCH.search(text))
    files = bool(_FILES.search(text))

    if has_ops and _SPEECH.search(text):
        notes.append(
            "If they correct a mishearing, call `correct_speech` with `heard` (wrong) and `meant` (right). "
            "Use `list_speech_corrections` if they ask what speech VOID has learned."
        )
    if has_ops and _MEMORY.search(text):
        if re.search(r"\b(recall|remember what|what do you (recall|remember)|list memories)\b", text, re.I):
            notes.append(
                "Call `recall_memory` or `list_memories` before answering from memory — include routines."
            )
        elif re.search(r"\b(routine|every (morning|day|week)|habit|how i (like|usually))\b", text, re.I):
            notes.append("Call `remember_routine` with the workflow in one or two clear sentences.")
        else:
            notes.append("Call `remember` with the fact to store. Confirm briefly after it succeeds.")
    if has_ops and _LIST.search(text):
        notes.append(
            "Use `list_projects`, `list_workflows`, `list_agents`, or `list_memories` as fits the ask — "
            "do not invent the list."
        )
    if has_ops and (agentic or project or (search and agentic)):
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
    if search:
        notes.append(
            "Use `web_search` and `news_search` (and `read_page` when snippets are thin) until the "
            "comparison or research question is covered. Answer from tool results; link sources."
        )
    if files:
        notes.append(
            "Create the deliverables with `create_spreadsheet` and/or `create_document` using real "
            "content from the research. Chat Artifacts show Open / Folder / Expand — full drive paths "
            "are the downloadable locations. Never claim files exist until tools succeed."
        )
    if _REVEAL.search(text):
        notes.append("Call `reveal_file` for the latest file this turn, or ask which path if none.")
    if _PC.search(text) or _BROWSER.search(text):
        notes.append(
            "Use PC tools as needed: `check_notifications` (read text when they ask who/what), "
            "`list_windows` / `focus_window`, `open_app` / `open_website`, `open_remote_desktop`, "
            "`running_apps`, `take_screenshot`. Log what you did in the reply."
        )
    if _BROWSER.search(text):
        notes.append(
            "Browser work is mandatory this turn: you MUST call `open_website` before answering. "
            "For play/watch on YouTube: `web_search` for the topic, then `open_website` with a "
            "https://www.youtube.com/watch?v=... URL from those results (Chrome opens automatically). "
            "A /results page is not playback. Music: https://music.youtube.com/search?q=... ; "
            "Google: https://www.google.com/search?q=... . Do NOT call `open_app` for Chrome unless they "
            "said Chrome. Never retry a refused open_app — switch to open_website. "
            "Never say a video is playing — only that open_website verified the URL and a browser window. "
            "If they say they do not see the video, call open_website again and focus_window/Chrome. "
            "If approval is required, wait for Allow in chat."
        )
    if not notes:
        return None
    body = " ".join(notes)
    return (
        f"\n\n[VOID hub: Chat controls memory, projects, agents, workflows, search, files, and this PC. {body} "
        "Do the tools — do not only describe them. Drop any prior topic that does not match this ask.]"
    )
