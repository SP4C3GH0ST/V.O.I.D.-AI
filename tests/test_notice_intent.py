"""Notification follow-ups like 'yeah tell me' must read text, not only counts."""

from void.runtime.notice_intent import wants_notice_text, wants_notifications


def test_direct_read_ask() -> None:
    assert wants_notice_text("read my notifications")
    assert wants_notifications("Any notifications?")


def test_followup_after_notification_summary() -> None:
    history = [
        {"role": "user", "content": "List my notifications"},
        {
            "role": "assistant",
            "content": "You have 20 notifications from Cursor and 1 from WhatsApp, sir.",
        },
    ]
    assert wants_notice_text("yeah tell me", history)
    assert wants_notice_text("read it out", history)
    assert wants_notice_text("what do they say", history)
    assert not wants_notice_text("yeah tell me", [])  # no prior notice context
