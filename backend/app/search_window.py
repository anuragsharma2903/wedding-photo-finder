"""Is guest search open for an event? (ON/OFF switch + automatic close date.)"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .config import settings
from .models import Event

CLOSED_MESSAGE = "Photo search for this event is closed. Please contact the couple or photographer."


def today_local() -> dt.date:
    return dt.datetime.now(ZoneInfo(settings.app_timezone)).date()


def is_search_open(event: Event, today: dt.date | None = None) -> bool:
    if not event.search_enabled:
        return False
    if event.search_closes_on is not None:
        # Open through the whole close day, closed from the next day on.
        return (today or today_local()) <= event.search_closes_on
    return True


def require_search_open(event: Event) -> None:
    if not is_search_open(event):
        raise HTTPException(403, CLOSED_MESSAGE)
