"""Talking to V.O.I.D. over the real API: a task set up by questions, which window to use, and how it ends."""

import asyncio
import re
from typing import Any

import pytest

from services.api.dialogue import NEW_ONE
from void.personal import habits
from void.personal.profile import learn_address
from void.runtime.fixture import FIXTURE_PREFIX

from .test_api import Api, _new_conversation, _send, api  # noqa: F401

pytestmark = pytest.mark.integration


async def _say(api: Api, conv: str, text: str, **extra: Any) -> dict[str, Any]:  # noqa: F811
    """Send one message and return the payload of the finished reply."""
    sent = await _send(api, conv, text, **extra)
    assert sent.status_code == 202, sent.text
    run_id = sent.json()["run"]["id"]
    for _ in range(200):
        history = (await api.http.get(f"/v1/conversations/{conv}/history?limit=5000")).json()
        for event in history:
            if event["run_id"] == run_id and event["type"] == "model.stream.completed":
                return dict(event["payload"])
        await asyncio.sleep(0.05)
    raise AssertionError(f"no reply to {text!r}")


async def test_a_task_is_made_by_answering_one_question_at_a_time(api: Api) -> None:  # noqa: F811
    learn_address("call me sir")
    conv = await _new_conversation(api)
    asked = await _say(api, conv, "schedule a task", timezone="Europe/London")
    assert "topic" in asked["text"].casefold() and "sir" in asked["text"]
    assert asked["dialogue"]["kind"] == "task"

    named = await _say(api, conv, "Solar policy in India")
    assert "name" in named["text"].casefold() and "unnamed" in named["text"].casefold()

    # Something else in between is answered, and the questions wait.
    aside = await _say(api, conv, "what is the capital of France?")
    assert aside["text"].startswith(FIXTURE_PREFIX) and aside["dialogue"]["paused"]
    back = await _say(api, conv, "back to the task")
    assert "name" in back["text"].casefold()

    await _say(api, conv, "leave it unnamed")
    await _say(api, conv, "subsidies, prices and what changed this week")
    await _say(api, conv, "online")
    await _say(api, conv, "medium")
    await _say(api, conv, "every monday and thursday at 8 am")
    last = await _say(api, conv, "word and markdown")
    assert last["dialogue"]["step"] == "confirm", last
    made = await _say(api, conv, "just activate it")
    assert "active" in made["text"] and "Monday and Thursday at 08:00" in made["text"], made["text"]
    assert "dialogue" not in made

    plans = (await api.http.get("/v1/projects")).json()
    plan = next(p for p in plans if p["id"] == made["task"]["project_id"])
    assert plan["status"] == "active" and "Solar policy" in plan["name"]
    schedules = (await api.http.get(f"/v1/projects/{plan['id']}/schedules")).json()
    assert sorted(s["weekday"] for s in schedules) == [0, 3]
    assert {(s["hour"], s["minute"], s["timezone"]) for s in schedules} == {(8, 0, "Europe/London")}
    assert (await api.http.get(f"/v1/project-runs?project_id={plan['id']}")).json() == []


async def test_that_will_be_all_ends_it_without_asking_the_model(api: Api) -> None:  # noqa: F811
    conv = await _new_conversation(api)
    assert (await _say(api, conv, "hello"))["text"].startswith(FIXTURE_PREFIX)
    ended = await _say(api, conv, "that will be all")
    assert not ended["text"].startswith(FIXTURE_PREFIX) and len(ended["text"]) < 60


async def test_an_open_window_is_used_without_asking(api: Api) -> None:  # noqa: F811
    talk = api.app.state.void.dialogue
    talk.open_titles = lambda app: [app]
    talk.open_tab = lambda site: "lofi - YouTube"
    conv = await _new_conversation(api)
    here = await _say(api, conv, "search for adobe in the microsoft store")
    assert "dialogue" not in here and "in the window that is already open" in here["text"]
    tab = await _say(api, conv, "search lofi beats on youtube")
    assert "dialogue" not in tab and "echo: search lofi beats on youtube" in tab["text"]
    # A general wish counts for every app, until it is taken back.
    await _say(api, conv, "from now on always open a new window for everything")
    assert "in a new window" in (await _say(api, conv, "search for adobe in the microsoft store"))["text"]
    assert "in a new tab" in (await _say(api, conv, "search lofi beats on youtube"))["text"]
    await _say(api, conv, "use the existing open tabs from now on, never open new windows")
    assert "already open" in (await _say(api, conv, "search for adobe in the microsoft store"))["text"]


async def test_who_wants_to_be_asked_is_offered_the_open_window(api: Api) -> None:  # noqa: F811
    habits.learn_window("always ask me which window to use")
    talk = api.app.state.void.dialogue
    talk.open_titles = lambda app: [app]
    conv = await _new_conversation(api)
    asked = await _say(api, conv, "search for adobe in the microsoft store")
    assert "already open" in asked["text"] and NEW_ONE in asked["options"]
    # The model side gets the whole request, with the window that was chosen.
    done = await _say(api, conv, "a new one")
    assert "Microsoft Store" in done["text"] and "in a new window" in done["text"]

    # Nothing open: there is nothing to ask.
    talk.open_titles = lambda app: []
    assert "dialogue" not in await _say(api, conv, "search for adobe in the microsoft store")

    # "Always" is remembered for this app.
    talk.open_titles = lambda app: [app]
    await _say(api, conv, "search for adobe in the microsoft store")
    await _say(api, conv, "Always use the open one")
    assert habits.preferred_window("Microsoft Store") == "here"
    assert "dialogue" not in await _say(api, conv, "search for figma in the microsoft store")


async def test_the_greeting_uses_the_name_it_was_taught(api: Api) -> None:  # noqa: F811
    plain = (await api.http.get("/v1/greeting")).json()
    assert plain["hello"].startswith("Good ") and "," not in plain["hello"]
    assert plain["heading"].startswith("What's on your mind") and plain["news"] is None
    await api.http.post("/v1/memories", json={"content": "Always call me Captain"})
    named = (await api.http.get("/v1/greeting")).json()
    assert named["hello"].endswith(", Captain.") and named["line"] != plain["line"]


async def test_a_site_that_is_open_in_chrome_is_asked_about_once(api: Api) -> None:  # noqa: F811
    habits.learn_window("ask me before opening a new tab from now on")
    looked: list[str] = []

    def open_tab(site: str) -> str | None:
        looked.append(site)
        return "lofi - YouTube" if site == "youtube.com" else None

    api.app.state.void.dialogue.open_tab = open_tab
    conv = await _new_conversation(api)
    asked = await _say(api, conv, "search lofi beats on youtube")
    assert asked["dialogue"]["kind"] == "tab" and "YouTube is already open" in asked["text"]
    fresh = await _say(api, conv, "a new tab please")
    assert "search lofi beats on youtube, in a new tab" in fresh["text"]

    # Playing something, a tab named by the owner and a site that is not open need no question.
    for text in (
        "play lofi beats on youtube",
        "search lofi beats on youtube in a new tab",
        "search shoes on amazon",
    ):
        assert "dialogue" not in await _say(api, conv, text)
    assert "music.youtube.com" not in looked

    await _say(api, conv, "search rain sounds on youtube")
    assert "search rain sounds on youtube" in (await _say(api, conv, "always use the open one"))["text"]
    settled = await _say(api, conv, "search piano on youtube")
    assert "dialogue" not in settled and "echo: search piano on youtube" in settled["text"]


async def test_a_task_says_what_it_does_and_names_its_files_after_itself(api: Api) -> None:  # noqa: F811
    plan = (
        await api.http.post(
            "/v1/projects/demo-report", json={"topic": "Tide pools", "depth": "brief", "saves": ["note"]}
        )
    ).json()
    await api.http.post(f"/v1/projects/{plan['id']}/activate")
    run = (await api.http.post(f"/v1/projects/{plan['id']}/runs")).json()
    for _ in range(200):
        run = (await api.http.get(f"/v1/project-runs/{run['id']}")).json()
        if run["status"] in ("succeeded", "failed", "waiting_approval"):
            break
        await asyncio.sleep(0.05)
    # Started by the owner, so it goes through to the end by itself.
    assert run["status"] == "succeeded", run
    assert [re.sub(r"\d{4}-\d\d-\d\d", "DATE", a) for a in run["artifacts"]] == [
        "projects/Tide pools task/Tide pools report DATE.txt"
    ]
