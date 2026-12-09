"""ORM models: Event -> Photo -> Face (one row per detected face 'window')."""
from __future__ import annotations

import datetime as dt

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

EMBEDDING_DIM = 512


class PhotoStatus:
    PENDING = "pending"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    event_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    pin_hash: Mapped[str | None] = mapped_column(String(200), nullable=True)
    match_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Guest search switch + optional automatic close date (search closes after this day).
    search_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    search_closes_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)

    # Google Drive folder ids (created lazily on first upload)
    drive_folder_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    drive_originals_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    drive_previews_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    drive_thumbs_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    photos: Mapped[list[Photo]] = relationship(
        back_populates="event", cascade="all, delete-orphan", passive_deletes=True
    )


class Photo(Base):
    __tablename__ = "photos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(300))
    content_type: Mapped[str] = mapped_column(String(100), default="image/jpeg")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)

    drive_original_id: Mapped[str] = mapped_column(String(128))
    drive_preview_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    drive_thumb_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)

    status: Mapped[str] = mapped_column(String(20), default=PhotoStatus.PENDING, index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    face_count: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    event: Mapped[Event] = relationship(back_populates="photos")
    faces: Mapped[list[Face]] = relationship(
        back_populates="photo", cascade="all, delete-orphan", passive_deletes=True
    )


class Face(Base):
    __tablename__ = "faces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    photo_id: Mapped[int] = mapped_column(ForeignKey("photos.id", ondelete="CASCADE"))
    # Denormalised so the similarity query never needs a join to filter by event.
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    # [x1, y1, x2, y2] as fractions (0-1) of the image, orientation-corrected.
    bbox: Mapped[list[float]] = mapped_column(JSON)
    det_score: Mapped[float] = mapped_column(Float)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))

    photo: Mapped[Photo] = relationship(back_populates="faces")

    __table_args__ = (
        Index("ix_faces_event_id", "event_id"),
        Index("ix_faces_photo_id", "photo_id"),
    )
