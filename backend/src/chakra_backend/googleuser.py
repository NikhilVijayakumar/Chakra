"""A person's Google account, connected once on this computer, used only to create folders and spreadsheets.

The service account has no storage quota (Google refuses it any new file), so new files are created as a person
and shared with the service account. Everything afterwards, reading and writing, uses the service account alone.
The refresh token is a secret setting; it is never returned. Scope drive.file: only files Chakra itself created.
"""
from __future__ import annotations

import json
from pathlib import Path

from .errors import ChakraError

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
ROOT_NAME = "Chakra Projects"
FOLDER = "application/vnd.google-apps.folder"
SHEET = "application/vnd.google-apps.spreadsheet"


class GoogleUser:
    def __init__(self, settings) -> None:
        self._s = settings
        self._svc = None

    def _client(self) -> dict:
        p = self._s.get("oauth_client_path")
        if not p or not Path(p).is_file():
            raise ChakraError("config_missing", "oauth_client_path is not set to the Google OAuth client file")
        try:
            data = json.loads(Path(p).read_text("utf-8"))
            return data.get("installed") or data["web"]
        except Exception:
            raise ChakraError("config_missing", "the Google OAuth client file is invalid") from None

    def status(self) -> dict:
        p = self._s.get("oauth_client_path")
        return {"clientConfigured": bool(p and Path(p).is_file()), "signedIn": bool(self._s.get("google_refresh_token")),
                "account": self._s.get("google_account")}

    def require(self) -> None:
        if not self._s.get("google_refresh_token"):
            raise ChakraError("signin_required", "Connect a Google account in Settings first: new spreadsheets are created in it.")

    def _drive(self):
        if self._svc is None:
            self.require()
            try:
                from google.oauth2.credentials import Credentials
                from googleapiclient.discovery import build

                c = self._client()
                creds = Credentials(None, refresh_token=self._s.get("google_refresh_token"), token_uri=c["token_uri"],
                                    client_id=c["client_id"], client_secret=c["client_secret"], scopes=SCOPES)
                self._svc = build("drive", "v3", credentials=creds, cache_discovery=False)
            except ChakraError:
                raise
            except Exception as e:
                raise ChakraError("google_unavailable", f"cannot open Google Drive: {type(e).__name__}") from e
        return self._svc

    def _do(self, what: str, fn):
        try:
            return fn(self._drive())
        except ChakraError:
            raise
        except Exception as e:
            if "invalid_grant" in str(e):  # revoked or expired: connect again
                self._s.set("google_refresh_token", None)
                self._svc = None
                raise ChakraError("signin_required", "The Google sign-in expired. Connect the account again in Settings.") from e
            raise ChakraError("google_unavailable", f"{what} failed: {type(e).__name__}") from e

    def signin(self) -> dict:
        try:
            from google_auth_oauthlib.flow import InstalledAppFlow
        except Exception as e:
            raise ChakraError("google_unavailable", "Google sign-in support is not installed") from e
        self._client()  # fails early when the client file is missing
        try:
            flow = InstalledAppFlow.from_client_secrets_file(self._s.get("oauth_client_path"), SCOPES)
            creds = flow.run_local_server(port=0, timeout_seconds=180, access_type="offline", prompt="consent",
                                          authorization_prompt_message="", success_message="Chakra is connected. You can close this tab.")
        except Exception as e:
            raise ChakraError("google_unavailable", f"sign-in did not complete: {type(e).__name__}") from e
        if not creds.refresh_token:
            raise ChakraError("google_unavailable", "Google gave no refresh token; try again")
        self._s.set("google_refresh_token", creds.refresh_token)
        self._svc = None
        try:
            who = self._do("read account", lambda d: d.about().get(fields="user(emailAddress)").execute())["user"]["emailAddress"]
        except ChakraError:
            who = None
        self._s.set("google_account", who)
        return self.status()

    def signout(self) -> dict:
        self._s.set("google_refresh_token", None)
        self._s.set("google_account", None)
        self._svc = None
        return self.status()

    def root_folder(self) -> str:
        """The `Chakra Projects` folder in the connected account: found by remembered id, else created."""
        known = self._s.get("projects_root_folder")
        if known:
            try:
                f = self._do("check folder", lambda d: d.files().get(fileId=known, fields="id,trashed").execute())
                if not f.get("trashed"):
                    return known
            except ChakraError as e:
                if e.code == "signin_required":
                    raise
        made = self.create_folder(ROOT_NAME, None)
        self._s.set("projects_root_folder", made)
        return made

    def create_folder(self, name: str, parent: str | None) -> str:
        body = {"name": name, "mimeType": FOLDER, **({"parents": [parent]} if parent else {})}
        return self._do("create folder", lambda d: d.files().create(body=body, fields="id").execute())["id"]

    def create_spreadsheet(self, title: str, parent: str | None) -> str:
        body = {"name": title, "mimeType": SHEET, **({"parents": [parent]} if parent else {})}
        return self._do("create spreadsheet", lambda d: d.files().create(body=body, fields="id").execute())["id"]

    def share(self, file_id: str, emails: list[str]) -> None:
        def go(d):
            for e in emails:
                d.permissions().create(fileId=file_id, body={"type": "user", "role": "writer", "emailAddress": e},
                                       sendNotificationEmail=False).execute()

        self._do("share", go)


def status(ctx, req):
    return ctx.drive.status()


def signin(ctx, req):
    return ctx.drive.signin()


def signout(ctx, req):
    return ctx.drive.signout()
