"""Central configuration, read from environment variables (see .env.example)."""
from __future__ import annotations

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(url: str) -> str:
    """Render (and Heroku-style hosts) hand out ``postgres://`` URLs.

    SQLAlchemy 2 rejects the ``postgres`` scheme, and we want the psycopg 3
    driver explicitly, so rewrite to ``postgresql+psycopg://``.
    """
    url = url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- core infrastructure -------------------------------------------------
    database_url: str = "postgresql+psycopg://wedding:wedding@localhost:5432/wedding"
    redis_url: str = "redis://localhost:6379/0"

    # --- security --------------------------------------------------------------
    admin_secret_key: str = "change-me-admin"
    signing_secret: str = "change-me-signing-secret"
    media_token_ttl_seconds: int = 60 * 60 * 24  # signed photo links live 24 h
    guest_token_ttl_seconds: int = 60 * 60 * 12

    # --- web ---------------------------------------------------------------------
    cors_origins: str = "http://localhost:5173"
    public_frontend_url: str = "http://localhost:5173"

    # --- Google Drive storage ---------------------------------------------------
    # "oauth"            -> your own Google account via refresh token (works with free Gmail)
    # "service_account"  -> service account; ROOT folder MUST live in a Shared Drive
    gdrive_auth_mode: str = "oauth"
    gdrive_client_id: str = ""
    gdrive_client_secret: str = ""
    gdrive_refresh_token: str = ""
    gdrive_service_account_json: str = ""  # raw JSON or base64 of the key file
    gdrive_root_folder_id: str = ""  # optional in oauth mode, required for service_account
    gdrive_root_folder_name: str = "Wedding Photo Finder"

    # --- face engine -------------------------------------------------------------
    model_dir: str = "/models"
    model_pack: str = "buffalo_sc"
    det_size: int = 640
    ort_threads: int = 1
    working_max_side: int = 1280
    preview_max_side: int = 1920
    thumb_max_side: int = 480
    min_face_px: int = 40
    min_det_score: float = 0.6
    match_threshold: float = 0.42
    max_results: int = 500
    preload_model: bool = True

    # Time zone used for the automatic "search closes on" date.
    app_timezone: str = "Asia/Kolkata"

    # How often (minutes) the in-process worker checks event Drive folders for
    # photos uploaded directly in Google Drive. 0 = only when "Sync now" is clicked.
    drive_sync_minutes: int = 5

    # --- uploads -------------------------------------------------------------------
    max_upload_mb: int = 40
    max_selfie_mb: int = 12

    # --- worker --------------------------------------------------------------------
    # "inprocess": background thread in the API process, Postgres as the queue
    #              (Render free plan: one process, one model copy, no Redis needed)
    # "celery":    Celery + Redis with a separate worker service (paid plans)
    queue_mode: str = "inprocess"
    run_worker: bool = True  # set false in tests
    stuck_after_minutes: int = 15

    @field_validator("database_url")
    @classmethod
    def _fix_db_url(cls, v: str) -> str:
        return normalize_database_url(v)

    @field_validator("queue_mode")
    @classmethod
    def _check_queue_mode(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in {"inprocess", "celery"}:
            raise ValueError("QUEUE_MODE must be 'inprocess' or 'celery'")
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
