"""Project DAG validator, compiler, templates, and timezone-aware weekly scheduler math.

A project plan is validated data (nodes + directed edges). Cycles, dangling edges, unknown node kinds,
excessive retries, and secret-bearing prompts are rejected before anything is stored.
"""

from __future__ import annotations

import re
from collections import deque
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from void.domain.models import NodeKind, ProjectEdgeSpec, ProjectNodeSpec
from void.memory import looks_like_secret

MAX_NODES = 24
MAX_EDGES = 64
MAX_RETRIES_CAP = 3
_NODE_ID = re.compile(r"[a-z][a-z0-9_-]{0,47}")


class ProjectPlanError(ValueError):
    """The project DAG broke a validation rule. Safe to show to the owner."""


def validate_dag(nodes: list[ProjectNodeSpec], edges: list[ProjectEdgeSpec]) -> list[ProjectNodeSpec]:
    """Validate nodes and edges, returning nodes in topological execution order.

    Raises ProjectPlanError on cycles, duplicate/invalid IDs, dangling edges, or unsafe prompts.
    """
    if not nodes:
        raise ProjectPlanError("project plan must have at least one node")
    if len(nodes) > MAX_NODES:
        raise ProjectPlanError(f"project plan exceeds maximum of {MAX_NODES} nodes")
    if len(edges) > MAX_EDGES:
        raise ProjectPlanError(f"project plan exceeds maximum of {MAX_EDGES} edges")

    by_id: dict[str, ProjectNodeSpec] = {}
    for node in nodes:
        if not _NODE_ID.fullmatch(node.id):
            raise ProjectPlanError(
                f"invalid node id {node.id!r}; use lowercase letters, digits, hyphens, underscores"
            )
        if node.id in by_id:
            raise ProjectPlanError(f"duplicate node id {node.id!r}")
        if not node.title.strip() or len(node.title) > 120:
            raise ProjectPlanError(f"node {node.id!r} title must be 1-120 characters")
        if len(node.prompt) > 4_000:
            raise ProjectPlanError(f"node {node.id!r} prompt exceeds 4,000 characters")
        if looks_like_secret(node.prompt) or looks_like_secret(node.title):
            raise ProjectPlanError(f"node {node.id!r} must not contain passwords, tokens, or keys")
        if not (0 <= node.max_retries <= MAX_RETRIES_CAP):
            raise ProjectPlanError(f"node {node.id!r} max_retries must be 0..{MAX_RETRIES_CAP}")
        by_id[node.id] = node

    adj: dict[str, list[str]] = {nid: [] for nid in by_id}
    indegree: dict[str, int] = {nid: 0 for nid in by_id}
    seen_edges: set[tuple[str, str]] = set()

    for edge in edges:
        if edge.source not in by_id:
            raise ProjectPlanError(f"edge references unknown source node {edge.source!r}")
        if edge.target not in by_id:
            raise ProjectPlanError(f"edge references unknown target node {edge.target!r}")
        if edge.source == edge.target:
            raise ProjectPlanError(f"self-loop on node {edge.source!r} is not allowed")
        pair = (edge.source, edge.target)
        if pair in seen_edges:
            raise ProjectPlanError(f"duplicate edge {edge.source!r} -> {edge.target!r}")
        seen_edges.add(pair)
        adj[edge.source].append(edge.target)
        indegree[edge.target] += 1

    # Kahn's algorithm for deterministic topological order + cycle detection.
    queue: deque[str] = deque(sorted(nid for nid, deg in indegree.items() if deg == 0))
    ordered: list[ProjectNodeSpec] = []
    while queue:
        nid = queue.popleft()
        ordered.append(by_id[nid])
        for nxt in sorted(adj[nid]):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)

    if len(ordered) != len(by_id):
        raise ProjectPlanError("project plan contains a cycle; workflows must be acyclic DAGs")
    return ordered


def dependencies_of(edges: list[ProjectEdgeSpec]) -> dict[str, list[str]]:
    """Map each target node id to its sorted prerequisite node ids."""
    deps: dict[str, list[str]] = {}
    for e in edges:
        deps.setdefault(e.target, []).append(e.source)
    for k in deps:
        deps[k].sort()
    return deps


def next_weekly_run(
    *, timezone: str, weekday: int, hour: int, minute: int, after: datetime | None = None
) -> datetime:
    """Compute the next UTC occurrence for a weekly schedule, handling DST transitions safely.

    weekday: 0=Monday .. 6=Sunday.
    """
    if not (0 <= weekday <= 6):
        raise ProjectPlanError("weekday must be 0 (Monday) through 6 (Sunday)")
    if not (0 <= hour <= 23) or not (0 <= minute <= 59):
        raise ProjectPlanError("hour must be 0..23 and minute 0..59")
    try:
        tz = ZoneInfo(timezone)
    except ZoneInfoNotFoundError as e:
        raise ProjectPlanError(f"unknown timezone {timezone!r}") from e

    now_utc = (after or datetime.now(UTC)).astimezone(UTC)
    now_local = now_utc.astimezone(tz)
    days_ahead = (weekday - now_local.weekday()) % 7
    candidate_date = now_local.date() + timedelta(days=days_ahead)
    candidate_local = datetime(
        candidate_date.year, candidate_date.month, candidate_date.day, hour, minute, tzinfo=tz
    )
    if candidate_local.astimezone(UTC) <= now_utc:
        candidate_date = candidate_date + timedelta(days=7)
        candidate_local = datetime(
            candidate_date.year, candidate_date.month, candidate_date.day, hour, minute, tzinfo=tz
        )
    return candidate_local.astimezone(UTC)


def demo_report_plan(topic: str) -> tuple[str, str, list[ProjectNodeSpec], list[ProjectEdgeSpec]]:
    """Multi-agent cited report DAG: research -> review -> owner approval -> artifact -> notify."""
    clean = topic.strip() or "solar policy"
    if len(clean) > 120 or looks_like_secret(clean):
        raise ProjectPlanError("topic is invalid")
    title = f"{clean[0].upper()}{clean[1:]} Cited Report"
    desc = f"Multi-step durable report on {clean} with owner approval before publishing the artifact."
    nodes = [
        ProjectNodeSpec(
            id="research",
            kind=NodeKind.AGENT,
            title="Research public sources",
            prompt=(
                f"Research {clean} from public web sources. Write a substantial brief (at least 400 words) with "
                "concrete facts, dates, and named sources. Every material claim needs a source URL. "
                "Do not return only a title or a one-line summary."
            ),
            max_retries=1,
        ),
        ProjectNodeSpec(
            id="review",
            kind=NodeKind.AGENT,
            title="Review claims and citations",
            prompt=(
                "Rewrite the research into a clear cited report the owner can keep. Keep every source URL. "
                "Expand thin sections. Output the full report body (headings, bullets, citations) — not a "
                "one-line approval note."
            ),
            max_retries=1,
        ),
        ProjectNodeSpec(
            id="approve_publish",
            kind=NodeKind.APPROVAL,
            title="Owner approval before saving report",
            prompt="Review the researched and checked brief before writing the final report artifact.",
            max_retries=0,
        ),
        ProjectNodeSpec(
            id="write_artifact",
            kind=NodeKind.ARTIFACT,
            title="Write cited report to workspace",
            prompt=f"Cited report on {clean}",
            max_retries=0,
            effect_key="write_report",
        ),
        ProjectNodeSpec(
            id="notify_done",
            kind=NodeKind.NOTIFY,
            title="Record completion in timeline",
            prompt="Report completed and saved to workspace.",
            max_retries=0,
            effect_key="notify_owner",
        ),
    ]
    edges = [
        ProjectEdgeSpec(source="research", target="review"),
        ProjectEdgeSpec(source="review", target="approve_publish"),
        ProjectEdgeSpec(source="approve_publish", target="write_artifact"),
        ProjectEdgeSpec(source="write_artifact", target="notify_done"),
    ]
    validate_dag(nodes, edges)
    return title, desc, nodes, edges


DEPTHS = ("brief", "medium", "deep", "full", "thesis")
SAVES = ("note", "docx", "sheet", "ppt", "artifact")
SAVE_FOR_DEPTH: dict[str, tuple[str, ...]] = {
    "brief": ("note", "docx"),
    "medium": ("note", "docx", "sheet"),
    "deep": ("note", "docx", "sheet", "ppt"),
    "full": ("artifact", "note", "docx", "sheet", "ppt"),
    "thesis": ("artifact", "note", "docx", "sheet", "ppt"),
}
_SAVE_NODE = {
    "note": ("write_note", "Save a Notepad file", "save_note"),
    "docx": ("write_docx", "Save a Word document", "save_docx"),
    "sheet": ("write_sheet", "Save a spreadsheet", "save_sheet"),
    "ppt": ("write_ppt", "Save a slide deck", "save_ppt"),
    "artifact": ("write_artifact", "Build the report page", "save_artifact"),
}
_DEPTH_RESEARCH = {
    "brief": "Write a short brief of about 250 words with the main facts.",
    "medium": "Write a medium brief of about 600 words, with named sources and dates.",
    "deep": "Write a detailed brief with sections, dates, named sources, and where claims disagree.",
    "full": "Write a substantial cited report of at least 800 words with headings and every source URL.",
    "thesis": (
        "Do the fullest research pass you can: history, current state, competing claims, gaps, and every "
        "source URL. Write the longest accurate brief the evidence supports."
    ),
}


def task_marker(*, depth: str, online: bool) -> str:
    return f"[[void depth={depth} online={1 if online else 0}]]"


def parse_task_marker(prompt: str) -> tuple[str | None, bool | None, str]:
    """Return depth, online flag, and the prompt with the marker removed."""
    text = prompt or ""
    match = re.match(r"^\[\[void depth=(brief|medium|deep|full|thesis) online=([01])\]\]\s*", text)
    if not match:
        return None, None, text
    return match.group(1), match.group(2) == "1", text[match.end() :]


def default_saves(depth: str) -> list[str]:
    if depth in {"brief", "medium", "deep"}:
        return ["note", "docx"]
    return ["artifact"]


def task_plan(
    topic: str,
    *,
    online: bool = True,
    depth: str = "full",
    saves: list[str] | None = None,
) -> tuple[str, str, list[ProjectNodeSpec], list[ProjectEdgeSpec]]:
    """Cited task DAG. Depth, online research, and save formats change the steps that actually run."""
    clean = topic.strip() or "solar policy"
    if len(clean) > 120 or looks_like_secret(clean):
        raise ProjectPlanError("topic is invalid")
    if depth not in DEPTHS:
        raise ProjectPlanError("depth must be brief, medium, deep, full, or thesis")
    if depth == "thesis" and not online:
        raise ProjectPlanError("thesis depth needs online research")
    chosen = list(saves) if saves else default_saves(depth)
    allowed = SAVE_FOR_DEPTH[depth]
    picked: list[str] = []
    for item in chosen:
        if item not in SAVES:
            raise ProjectPlanError(f"unknown save format {item!r}")
        if item not in allowed:
            raise ProjectPlanError(f"{item} is not available at {depth} depth")
        if item not in picked:
            picked.append(item)
    if not picked:
        picked = default_saves(depth)

    title = f"{clean[0].upper()}{clean[1:]} task"
    mode = "online research" if online else "offline research"
    desc = f"{depth} {mode} on {clean}, with owner approval before saving."
    marker = task_marker(depth=depth, online=online)
    source_line = (
        "Use web search, news search, encyclopedia article reads, and page reads. Keep every source URL."
        if online
        else "Use only the local model's own knowledge. Do not search the web or open pages."
    )
    research_title = "Research public sources" if online else "Research from local knowledge"
    nodes = [
        ProjectNodeSpec(
            id="research",
            kind=NodeKind.AGENT,
            title=research_title,
            prompt=(
                f"{marker}\nResearch {clean}. {source_line} {_DEPTH_RESEARCH[depth]} "
                "Every material claim needs a source when one exists. Do not return only a title."
            ),
            max_retries=1,
        ),
        ProjectNodeSpec(
            id="review",
            kind=NodeKind.AGENT,
            title="Review claims and citations",
            prompt=(
                f"{marker}\nRewrite the research into a clear report the owner can keep. "
                f"{_DEPTH_RESEARCH[depth]} Keep every source URL. Output the full report body."
            ),
            max_retries=1,
        ),
        ProjectNodeSpec(
            id="approve_publish",
            kind=NodeKind.APPROVAL,
            title="Owner approval before saving",
            prompt="Review the researched and checked brief before writing the chosen files.",
            max_retries=0,
        ),
    ]
    edges = [
        ProjectEdgeSpec(source="research", target="review"),
        ProjectEdgeSpec(source="review", target="approve_publish"),
    ]
    for item in picked:
        node_id, node_title, effect = _SAVE_NODE[item]
        nodes.append(
            ProjectNodeSpec(
                id=node_id,
                kind=NodeKind.ARTIFACT,
                title=node_title,
                prompt=f"{clean} report",
                max_retries=0,
                effect_key=effect,
            )
        )
        edges.append(ProjectEdgeSpec(source="approve_publish", target=node_id))
        edges.append(ProjectEdgeSpec(source=node_id, target="notify_done"))
    nodes.append(
        ProjectNodeSpec(
            id="notify_done",
            kind=NodeKind.NOTIFY,
            title="Record completion in timeline",
            prompt="Report completed and saved to workspace.",
            max_retries=0,
            effect_key="notify_owner",
        )
    )
    validate_dag(nodes, edges)
    return title, desc, nodes, edges
