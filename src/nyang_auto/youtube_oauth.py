"""Pure-stdlib Google OAuth2 client helpers for YouTube Data API v3."""

from __future__ import annotations

import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
DEFAULT_AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"
DEFAULT_CLIENT_SECRET_PATH = Path("secrets/youtube_client_secret.json")
DEFAULT_TOKEN_PATH = Path("secrets/youtube_token.json")


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes


TransportFn = Callable[[str, str, dict[str, str], bytes | None], HttpResponse]


@dataclass(frozen=True)
class OAuthClientCredentials:
    client_id: str
    client_secret: str
    auth_uri: str = DEFAULT_AUTH_URI
    token_uri: str = DEFAULT_TOKEN_URI


def default_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
) -> HttpResponse:
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return HttpResponse(status=resp.status, headers=resp_headers, body=resp.read())
    except urllib.error.HTTPError as exc:
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        return HttpResponse(status=exc.code, headers=resp_headers, body=exc.read())
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error calling YouTube API: {exc.reason}") from exc


def load_client_credentials(path: Path) -> OAuthClientCredentials:
    if not path.exists():
        raise FileNotFoundError(
            f"OAuth client secret file not found: {path}. "
            "Download a Desktop App OAuth client JSON from Google Cloud Console."
        )
    raw = json.loads(path.read_text(encoding="utf-8"))
    block = raw.get("installed") or raw.get("web") or raw
    client_id = str(block.get("client_id", "")).strip()
    client_secret = str(block.get("client_secret", "")).strip()
    if not client_id or not client_secret:
        raise ValueError(f"Invalid OAuth client secret JSON (missing client_id/client_secret): {path}")
    return OAuthClientCredentials(
        client_id=client_id,
        client_secret=client_secret,
        auth_uri=str(block.get("auth_uri") or DEFAULT_AUTH_URI),
        token_uri=str(block.get("token_uri") or DEFAULT_TOKEN_URI),
    )


def _write_secure_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def build_auth_url(creds: OAuthClientCredentials, redirect_uri: str, state: str) -> str:
    params = urllib.parse.urlencode(
        {
            "client_id": creds.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": YOUTUBE_UPLOAD_SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    )
    return f"{creds.auth_uri}?{params}"


def exchange_code_for_token(
    creds: OAuthClientCredentials,
    code: str,
    redirect_uri: str,
    transport: TransportFn = default_transport,
) -> dict[str, Any]:
    form = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    resp = transport(
        "POST",
        creds.token_uri,
        {"Content-Type": "application/x-www-form-urlencoded"},
        form,
    )
    if resp.status >= 400:
        raise RuntimeError(f"OAuth token exchange failed ({resp.status}): {resp.body.decode('utf-8', 'replace')}")
    data = json.loads(resp.body.decode("utf-8"))
    data["expires_at"] = int(time.time()) + int(data.get("expires_in", 3600))
    return data


def refresh_access_token(
    token_data: dict[str, Any],
    creds: OAuthClientCredentials,
    transport: TransportFn = default_transport,
) -> dict[str, Any]:
    refresh_token = str(token_data.get("refresh_token", "")).strip()
    if not refresh_token:
        raise RuntimeError("Saved YouTube token has no refresh_token; run `nyang-auto youtube-auth` again.")
    form = urllib.parse.urlencode(
        {
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")
    resp = transport(
        "POST",
        creds.token_uri,
        {"Content-Type": "application/x-www-form-urlencoded"},
        form,
    )
    if resp.status >= 400:
        raise RuntimeError(f"OAuth token refresh failed ({resp.status}): {resp.body.decode('utf-8', 'replace')}")
    refreshed = json.loads(resp.body.decode("utf-8"))
    merged = dict(token_data)
    merged["access_token"] = refreshed["access_token"]
    merged["token_type"] = refreshed.get("token_type", "Bearer")
    merged["expires_at"] = int(time.time()) + int(refreshed.get("expires_in", 3600))
    if refreshed.get("scope"):
        merged["scope"] = refreshed["scope"]
    return merged


def ensure_valid_access_token(
    client_secret_path: Path,
    token_path: Path,
    transport: TransportFn = default_transport,
    now_ts: int | None = None,
) -> str:
    if not token_path.exists():
        raise FileNotFoundError(
            f"YouTube OAuth token not found: {token_path}. Run `nyang-auto youtube-auth` first."
        )
    token_data = json.loads(token_path.read_text(encoding="utf-8"))
    current = int(time.time()) if now_ts is None else now_ts
    access_token = str(token_data.get("access_token", "")).strip()
    expires_at = int(token_data.get("expires_at", 0))
    if access_token and expires_at > current + 60:
        return access_token

    creds = load_client_credentials(client_secret_path)
    updated = refresh_access_token(token_data, creds, transport=transport)
    _write_secure_json(token_path, updated)
    return str(updated["access_token"])


def authorize_interactive(
    client_secret_path: Path,
    token_path: Path,
    open_browser: bool = True,
    manual_code: str = "",
    redirect_port: int = 0,
    transport: TransportFn = default_transport,
) -> dict[str, Any]:
    """Run loopback OAuth2 flow (or exchange a manually pasted auth code)."""
    creds = load_client_credentials(client_secret_path)
    if manual_code.strip():
        redirect_uri = f"http://127.0.0.1:{redirect_port or 8765}/callback"
        token_data = exchange_code_for_token(creds, manual_code.strip(), redirect_uri, transport=transport)
        _write_secure_json(token_path, token_data)
        return token_data

    state = secrets.token_urlsafe(16)
    received: dict[str, str] = {}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            received["code"] = qs.get("code", [""])[0]
            received["state"] = qs.get("state", [""])[0]
            received["error"] = qs.get("error", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body><h2>nyang-auto YouTube auth complete.</h2>"
                b"<p>You can close this tab and return to the terminal.</p></body></html>"
            )

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", redirect_port), CallbackHandler)
    actual_port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{actual_port}/callback"
    auth_url = build_auth_url(creds, redirect_uri=redirect_uri, state=state)
    print(f"Open this URL in your browser to authorize YouTube upload:\n{auth_url}\n")
    if open_browser:
        webbrowser.open(auth_url)

    server.timeout = 300
    try:
        server.handle_request()
    finally:
        server.server_close()

    if received.get("error"):
        raise RuntimeError(f"YouTube OAuth denied: {received['error']}")
    if received.get("state") != state or not received.get("code"):
        raise RuntimeError("YouTube OAuth callback did not receive a valid authorization code.")

    token_data = exchange_code_for_token(creds, received["code"], redirect_uri, transport=transport)
    _write_secure_json(token_path, token_data)
    return token_data
