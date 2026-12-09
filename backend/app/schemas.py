from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, Field


class EventCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    event_date: dt.date | None = None
    slug: str | None = Field(default=None, max_length=60)
    access_pin: str | None = Field(default=None, max_length=32)
    match_threshold: float | None = Field(default=None, ge=0.2, le=0.9)
    search_enabled: bool = True
    search_closes_on: dt.date | None = None


class EventUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    event_date: dt.date | None = None
    access_pin: str | None = Field(default=None, max_length=32)  # "" removes the PIN
    match_threshold: float | None = Field(default=None, ge=0.2, le=0.9)
    search_enabled: bool | None = None
    search_closes_on: dt.date | None = None  # send null to remove the date


class EventStats(BaseModel):
    total: int = 0
    pending: int = 0
    processing: int = 0
    done: int = 0
    failed: int = 0
    faces: int = 0


class EventOut(BaseModel):
    id: int
    name: str
    event_date: dt.date | None
    slug: str
    has_pin: bool
    match_threshold: float | None
    search_enabled: bool
    search_closes_on: dt.date | None
    search_open: bool  # final answer: switch ON and close date not passed
    drive_folder_url: str | None = None  # the event's "originals" folder in Google Drive
    guest_url: str
    created_at: dt.datetime
    stats: EventStats | None = None


class PhotoOut(BaseModel):
    id: int
    filename: str
    status: str
    error: str | None
    face_count: int
    thumb_url: str | None
    preview_url: str | None
    download_url: str


class PublicEvent(BaseModel):
    name: str
    event_date: dt.date | None
    slug: str
    requires_pin: bool
    search_open: bool
    closed_message: str | None = None


class UnlockIn(BaseModel):
    pin: str


class UnlockOut(BaseModel):
    guest_token: str


class MatchOut(BaseModel):
    photo_id: int
    similarity: float
    thumb_url: str | None
    preview_url: str | None
    download_url: str
    filename: str


class SearchOut(BaseModel):
    count: int
    threshold: float
    matches: list[MatchOut]
    zip_url: str | None
