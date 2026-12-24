"""Windows notifications, privately: which app has something, and nothing else until the owner asks.

Everything that lands in the Windows notification centre (apps, Phone Link, Bluetooth, system, hardware
toasts) is listed. `arrivals` never touches the text. `read` does, only after the owner said yes, pressed
Show, or asked for it in a message.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

MAX_TEXT = 1_000
_MESSENGERS = re.compile(
    r"whatsapp|telegram|discord|messenger|instagram|signal|teams|slack|skype|viber|wechat|phone link|"
    r"your phone|messages|outlook|mail|thunderbird|gmail|facebook|linkedin|snapchat|tiktok",
    re.IGNORECASE,
)
_OWN = re.compile(r"^(v\.?o\.?i\.?d\.?|void.*|electron)$", re.IGNORECASE)


@dataclass(frozen=True)
class Notice:
    id: int
    app: str
    message: bool
    """From an app for messages, rather than any other notification."""
    at: datetime


@dataclass(frozen=True)
class NoticeText:
    app: str
    title: str
    """For a message, the person or group it is from."""
    text: str


def _listener() -> Any:
    from winrt.windows.ui.notifications.management import UserNotificationListener

    return UserNotificationListener.current


def access() -> str:
    """allowed, denied, unspecified, or unavailable."""
    try:
        return str(_listener().get_access_status().name).lower()
    except Exception:
        return "unavailable"


async def _current() -> list[Any]:
    from winrt.windows.ui.notifications import NotificationKinds

    listener = _listener()
    # TOAST covers Action Center / banner alerts from apps, Phone Link, Bluetooth, battery, drivers, etc.
    kinds: Any = NotificationKinds.TOAST
    try:
        unknown = getattr(NotificationKinds, "UNKNOWN", None)
        if unknown is not None:
            kinds = kinds | unknown
    except TypeError:
        kinds = NotificationKinds.TOAST
    return list(await listener.get_notifications_async(kinds))


def _app(item: Any) -> str:
    try:
        return str(item.app_info.display_info.display_name).strip() or "an app"
    except Exception:
        # Some desktop and driver toasts register no display name.
        app_id = str(getattr(item, "app_id", "") or "").strip()
        if app_id:
            return app_id.rsplit("!", 1)[-1][:80] or "System"
        return "System"


def current() -> list[Notice]:
    """Everything in the notification centre: app and time only. Blocking; call from a worker thread."""
    found = []
    for item in asyncio.run(_current()):
        app = _app(item)
        if not _OWN.match(app):
            found.append(Notice(int(item.id), app, bool(_MESSENGERS.search(app)), item.creation_time))
    return sorted(found, key=lambda n: n.id)


def read(notice_id: int) -> NoticeText | None:
    """The words of one notification. None when it is gone. Blocking."""
    from winrt.windows.ui.notifications import KnownNotificationBindings

    for item in asyncio.run(_current()):
        if int(item.id) != notice_id:
            continue
        binding = item.notification.visual.get_binding(KnownNotificationBindings.toast_generic)
        lines = [str(e.text).strip() for e in binding.get_text_elements()] if binding is not None else []
        lines = [line for line in lines if line]
        return NoticeText(_app(item), (lines or [""])[0][:200], "\n".join(lines[1:])[:MAX_TEXT])
    return None
