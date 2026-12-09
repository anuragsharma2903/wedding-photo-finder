"""One-time helper: get a Google Drive refresh token for GDRIVE_REFRESH_TOKEN.

Run on your laptop (it opens a browser to sign in):

    pip install -r scripts/requirements.txt
    python scripts/gdrive_auth.py path/to/client_secret.json

`client_secret.json` is the "Desktop app" OAuth client you download from
Google Cloud Console (see README, "Google Drive setup"). The script prints the
three values to paste into Render.
"""
from __future__ import annotations

import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

# Full Drive access: needed so photos you upload by hand into the event folder
# can be imported. Use a Google account dedicated to the wedding photos.
SCOPES = ["https://www.googleapis.com/auth/drive"]


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    flow = InstalledAppFlow.from_client_secrets_file(path, SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    if not creds.refresh_token:
        sys.exit("No refresh token returned. Remove the app's access at "
                 "myaccount.google.com/permissions and run again.")
    with open(path) as f:
        info = json.load(f)
    client = info.get("installed") or info.get("web") or {}

    from googleapiclient.discovery import build

    about = build("drive", "v3", credentials=creds).about().get(fields="user").execute()
    print(f"\nSigned in as {about['user']['emailAddress']}. Paste these into Render:\n")
    print(f"GDRIVE_CLIENT_ID={client.get('client_id')}")
    print(f"GDRIVE_CLIENT_SECRET={client.get('client_secret')}")
    print(f"GDRIVE_REFRESH_TOKEN={creds.refresh_token}")
    print("\nKeep these secret. Never commit them to GitHub.")


if __name__ == "__main__":
    main()
