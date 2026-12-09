"""Google Drive object storage.

Render's container filesystem is ephemeral, so every image lives in Drive:

    <root folder>/
        <event-slug>/
            originals/   full-resolution files, exactly as uploaded
            previews/    1920px JPEGs for the gallery lightbox
            thumbs/      480px JPEGs for the grid

Auth modes (GDRIVE_AUTH_MODE):

* ``oauth`` (default): acts as *your* Google account via a refresh token, so
  files count against your normal Drive quota (15 GB free on Gmail). Uses the
  full ``drive`` scope so photos you put into the event folder by hand (in the
  Drive website/app) can be imported. Use a Google account dedicated to the
  wedding, because this scope can see everything in that account's Drive.
* ``service_account``: service accounts have NO storage quota of their own;
  uploads only work into a folder inside a **Shared Drive** (Google Workspace).

Files are never made public. The API streams them to browsers through
short-lived signed URLs (see routes/media.py).
"""
from __future__ import annotations

import base64
import io
import json
import logging
import threading
from collections.abc import Iterator

from .config import settings

log = logging.getLogger(__name__)

FOLDER_MIME = "application/vnd.google-apps.folder"
SCOPES_OAUTH = ["https://www.googleapis.com/auth/drive"]
SCOPES_SA = ["https://www.googleapis.com/auth/drive"]
CHUNK = 4 * 1024 * 1024


class StorageError(RuntimeError):
    pass


def _credentials():
    mode = settings.gdrive_auth_mode.lower().strip()
    if mode == "oauth":
        from google.oauth2.credentials import Credentials

        if not (
            settings.gdrive_client_id
            and settings.gdrive_client_secret
            and settings.gdrive_refresh_token
        ):
            raise StorageError(
                "GDRIVE_CLIENT_ID, GDRIVE_CLIENT_SECRET and GDRIVE_REFRESH_TOKEN must be set "
                "(run scripts/gdrive_auth.py once on your laptop to get the refresh token)."
            )
        return Credentials(
            token=None,
            refresh_token=settings.gdrive_refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=settings.gdrive_client_id,
            client_secret=settings.gdrive_client_secret,
            # None = keep whatever scope the refresh token was granted
            # (drive.file tokens keep working for website uploads).
            scopes=None,
        )
    if mode == "service_account":
        from google.oauth2 import service_account

        raw = settings.gdrive_service_account_json.strip()
        if not raw:
            raise StorageError("GDRIVE_SERVICE_ACCOUNT_JSON is empty")
        if not raw.startswith("{"):
            raw = base64.b64decode(raw).decode()
        if not settings.gdrive_root_folder_id:
            raise StorageError(
                "service_account mode needs GDRIVE_ROOT_FOLDER_ID pointing at a folder in a "
                "Shared Drive (service accounts cannot own files in My Drive)."
            )
        return service_account.Credentials.from_service_account_info(
            json.loads(raw), scopes=SCOPES_SA
        )
    raise StorageError(f"Unknown GDRIVE_AUTH_MODE {settings.gdrive_auth_mode!r}")


class DriveStorage:
    """Thin wrapper over Drive v3. One API client per thread (httplib2 is not thread-safe)."""

    def __init__(self) -> None:
        self._local = threading.local()
        self._root_id: str | None = settings.gdrive_root_folder_id or None
        self._root_lock = threading.Lock()

    # ------------------------------------------------------------------ client
    @property
    def svc(self):
        svc = getattr(self._local, "svc", None)
        if svc is None:
            from googleapiclient.discovery import build

            svc = build("drive", "v3", credentials=_credentials(), cache_discovery=False)
            self._local.svc = svc
        return svc

    # ----------------------------------------------------------------- folders
    def _find_folder(self, name: str, parent: str) -> str | None:
        safe = name.replace("\\", "\\\\").replace("'", "\\'")
        q = (
            f"name = '{safe}' and mimeType = '{FOLDER_MIME}' "
            f"and '{parent}' in parents and trashed = false"
        )
        res = (
            self.svc.files()
            .list(
                q=q,
                fields="files(id)",
                pageSize=1,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        files = res.get("files", [])
        return files[0]["id"] if files else None

    def ensure_folder(self, name: str, parent: str) -> str:
        existing = self._find_folder(name, parent)
        if existing:
            return existing
        meta = {"name": name, "mimeType": FOLDER_MIME, "parents": [parent]}
        f = self.svc.files().create(body=meta, fields="id", supportsAllDrives=True).execute()
        return f["id"]

    def root_id(self) -> str:
        if self._root_id:
            return self._root_id
        with self._root_lock:
            if not self._root_id:
                self._root_id = self.ensure_folder(settings.gdrive_root_folder_name, "root")
        return self._root_id

    def create_event_folders(self, slug: str) -> dict[str, str]:
        event_id = self.ensure_folder(slug, self.root_id())
        return {
            "folder": event_id,
            "originals": self.ensure_folder("originals", event_id),
            "previews": self.ensure_folder("previews", event_id),
            "thumbs": self.ensure_folder("thumbs", event_id),
        }

    # ------------------------------------------------------------------- files
    def upload_stream(self, fileobj, name: str, mime: str, parent: str) -> str:
        from googleapiclient.http import MediaIoBaseUpload

        media = MediaIoBaseUpload(fileobj, mimetype=mime, chunksize=CHUNK, resumable=True)
        req = self.svc.files().create(
            body={"name": name, "parents": [parent]},
            media_body=media,
            fields="id",
            supportsAllDrives=True,
        )
        response = None
        while response is None:
            _, response = req.next_chunk(num_retries=3)
        return response["id"]

    def upload_bytes(self, data: bytes, name: str, mime: str, parent: str) -> str:
        return self.upload_stream(io.BytesIO(data), name, mime, parent)

    def download_bytes(self, file_id: str) -> bytes:
        buf = io.BytesIO()
        for chunk in self.iter_file(file_id):
            buf.write(chunk)
        return buf.getvalue()

    def iter_file(self, file_id: str, chunk_size: int = CHUNK) -> Iterator[bytes]:
        """Stream a Drive file chunk by chunk without holding it all in memory."""
        from googleapiclient.http import MediaIoBaseDownload

        buf = io.BytesIO()
        req = self.svc.files().get_media(fileId=file_id, supportsAllDrives=True)
        downloader = MediaIoBaseDownload(buf, req, chunksize=chunk_size)
        done = False
        while not done:
            _, done = downloader.next_chunk(num_retries=3)
            data = buf.getvalue()
            if data:
                yield data
            buf.seek(0)
            buf.truncate(0)

    def delete(self, file_id: str | None) -> None:
        if not file_id:
            return
        try:
            self.svc.files().delete(fileId=file_id, supportsAllDrives=True).execute()
        except Exception as exc:  # already gone / permission: log, don't crash deletes
            log.warning("Drive delete %s failed: %s", file_id, exc)

    def list_files(self, folder_id: str) -> list[dict]:
        """Every non-folder file under folder_id, including sub-folders (recursive)."""
        out: list[dict] = []
        pending = [folder_id]
        seen: set[str] = set()
        while pending:
            parent = pending.pop()
            if parent in seen:
                continue
            seen.add(parent)
            token = None
            while True:
                res = (
                    self.svc.files()
                    .list(
                        q=f"'{parent}' in parents and trashed = false",
                        fields="nextPageToken, files(id, name, mimeType, size)",
                        pageSize=1000,
                        pageToken=token,
                        supportsAllDrives=True,
                        includeItemsFromAllDrives=True,
                    )
                    .execute()
                )
                for f in res.get("files", []):
                    if f["mimeType"] == FOLDER_MIME:
                        pending.append(f["id"])
                    else:
                        out.append(f)
                token = res.get("nextPageToken")
                if not token:
                    break
        return out

    @staticmethod
    def folder_url(folder_id: str | None) -> str | None:
        return f"https://drive.google.com/drive/folders/{folder_id}" if folder_id else None

    def ping(self) -> dict:
        """Used by the admin 'Check storage' button."""
        about = self.svc.about().get(fields="user(emailAddress),storageQuota").execute()
        return {"root_folder_id": self.root_id(), **about}


_storage: DriveStorage | None = None


def get_storage() -> DriveStorage:
    global _storage
    if _storage is None:
        _storage = DriveStorage()
    return _storage
