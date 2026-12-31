"""CLI subcommands for YouTube Shorts OAuth2 setup and resumable uploading."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from nyang_auto.upload_youtube import (
    DEFAULT_CLIENT_SECRET_PATH,
    DEFAULT_TOKEN_PATH,
    VALID_PRIVACY_STATUSES,
    authorize_interactive,
    upload_youtube_batch,
)


def _cmd_youtube_auth(args: argparse.Namespace) -> int:
    token_data = authorize_interactive(
        client_secret_path=Path(args.client_secret),
        token_path=Path(args.token),
        open_browser=not args.no_browser,
        manual_code=args.manual_code,
        redirect_port=args.port,
    )
    print(
        json.dumps(
            {
                "status": "authorized",
                "token_path": str(Path(args.token)),
                "has_refresh_token": bool(token_data.get("refresh_token")),
                "expires_at": token_data.get("expires_at"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _cmd_upload_youtube(args: argparse.Namespace) -> int:
    results = upload_youtube_batch(
        target=Path(args.target),
        limit=args.limit,
        client_secret_path=Path(args.client_secret),
        token_path=Path(args.token),
        privacy_status=args.privacy,
        category_id=args.category_id,
        publish_at=args.publish_at,
        made_for_kids=args.made_for_kids,
        dry_run=args.dry_run,
        force=args.force,
    )
    payload = [asdict(item) for item in results]
    print(json.dumps({"count": len(payload), "items": payload}, ensure_ascii=False, indent=2))
    return 0 if all(item.status != "failed" for item in results) else 1


def register_youtube_subcommands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p_auth = sub.add_parser("youtube-auth", help="Authorize local YouTube Data API v3 upload token")
    p_auth.add_argument("--client-secret", default=str(DEFAULT_CLIENT_SECRET_PATH))
    p_auth.add_argument("--token", default=str(DEFAULT_TOKEN_PATH))
    p_auth.add_argument("--port", type=int, default=0, help="Local loopback callback port (0 = auto)")
    p_auth.add_argument("--no-browser", action="store_true", help="Print auth URL without opening browser")
    p_auth.add_argument("--manual-code", default="", help="Exchange an authorization code directly")
    p_auth.set_defaults(func=_cmd_youtube_auth)

    p_up = sub.add_parser("upload-youtube", help="Upload rendered Shorts to YouTube Data API v3")
    p_up.add_argument("target", nargs="?", default="outputs", help="Single job output dir or outputs/ root")
    p_up.add_argument("--client-secret", default=str(DEFAULT_CLIENT_SECRET_PATH))
    p_up.add_argument("--token", default=str(DEFAULT_TOKEN_PATH))
    p_up.add_argument("--privacy", choices=list(VALID_PRIVACY_STATUSES), default="unlisted")
    p_up.add_argument("--category-id", default="22", help="YouTube category ID (default: 22 People & Blogs)")
    p_up.add_argument("--publish-at", default="", help="ISO-8601 UTC schedule time (requires --privacy private)")
    p_up.add_argument("--made-for-kids", action="store_true")
    p_up.add_argument("--limit", type=int, default=5, help="Max uploads per run (free quota ~5-6/day)")
    p_up.add_argument("--dry-run", action="store_true", help="Validate payload & MP4 without calling YouTube")
    p_up.add_argument("--force", action="store_true", help="Re-upload even if upload_receipt.json exists")
    p_up.set_defaults(func=_cmd_upload_youtube)
