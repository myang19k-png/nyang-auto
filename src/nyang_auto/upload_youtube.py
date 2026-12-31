"""Pure-stdlib YouTube Data API v3 resumable Shorts uploader with receipt idempotency."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nyang_auto.youtube_oauth import (
    DEFAULT_CLIENT_SECRET_PATH,
    DEFAULT_TOKEN_PATH,
    HttpResponse,
    TransportFn,
    authorize_interactive,
    default_transport,
    ensure_valid_access_token,
)

YOUTUBE_RESUMABLE_ENDPOINT = (
    "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
)
VALID_PRIVACY_STATUSES = ("private", "unlisted", "public")
HASHTAG_RE = re.compile(r"#([^\s#]+)")

__all__ = [
    "DEFAULT_CLIENT_SECRET_PATH",
    "DEFAULT_TOKEN_PATH",
    "VALID_PRIVACY_STATUSES",
    "HttpResponse",
    "UploadResult",
    "authorize_interactive",
    "build_video_metadata",
    "discover_uploadable_job_dirs",
    "upload_youtube_batch",
    "upload_youtube_short",
]


@dataclass(frozen=True)
class UploadResult:
    job_id: str
    status: str  # "uploaded" | "skipped_existing" | "dry_run" | "failed"
    video_path: str
    video_id: str = ""
    youtube_url: str = ""
    studio_url: str = ""
    privacy_status: str = ""
    receipt_path: str = ""
    metadata: dict[str, Any] | None = None
    error: str = ""


def build_video_metadata(
    publish_pack: dict[str, Any],
    privacy_status: str = "unlisted",
    category_id: str = "22",
    publish_at: str = "",
    made_for_kids: bool = False,
    ensure_shorts_tag: bool = True,
) -> dict[str, Any]:
    if privacy_status not in VALID_PRIVACY_STATUSES:
        raise ValueError(f"privacy_status must be one of {VALID_PRIVACY_STATUSES}")
    if publish_at.strip() and privacy_status != "private":
        raise ValueError("YouTube scheduled publishing (`publish_at`) requires privacy_status='private'.")

    platforms = publish_pack.get("platforms", {})
    yt = platforms.get("youtube_shorts") or {}
    raw_title = str(
        yt.get("title") or publish_pack.get("product", {}).get("name") or publish_pack.get("job_id", "Short")
    ).strip()
    description = str(yt.get("description") or "").strip()

    if ensure_shorts_tag and "#shorts" not in raw_title.lower() and "#shorts" not in description.lower():
        description = f"{description}\n#Shorts".strip()

    tags: list[str] = []
    seen: set[str] = set()
    for match in HASHTAG_RE.findall(f"{raw_title} {description}"):
        cleaned = match.strip()
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            tags.append(cleaned)
    if ensure_shorts_tag and "shorts" not in seen:
        tags.append("Shorts")

    locale = str(publish_pack.get("locale", "en-US"))
    lang = locale.split("-")[0].lower() if locale else "en"

    status_block: dict[str, Any] = {
        "privacyStatus": privacy_status,
        "selfDeclaredMadeForKids": bool(made_for_kids),
    }
    if publish_at.strip():
        status_block["publishAt"] = publish_at.strip()

    return {
        "snippet": {
            "title": raw_title[:100],
            "description": description[:5000],
            "tags": tags[:30],
            "categoryId": str(category_id),
            "defaultLanguage": lang,
        },
        "status": status_block,
    }


def _resolve_video_path(job_output_dir: Path, publish_pack: dict[str, Any]) -> Path:
    raw = str(publish_pack.get("video_file", "")).strip()
    if raw:
        candidate = Path(raw)
        if candidate.exists():
            return candidate
        rel = job_output_dir / candidate.name
        if rel.exists():
            return rel
    fallback = job_output_dir / f"{publish_pack.get('job_id', job_output_dir.name)}.mp4"
    if fallback.exists():
        return fallback
    raise FileNotFoundError(f"Rendered MP4 not found for job in {job_output_dir}")


def upload_youtube_short(
    job_output_dir: Path,
    *,
    client_secret_path: Path = DEFAULT_CLIENT_SECRET_PATH,
    token_path: Path = DEFAULT_TOKEN_PATH,
    privacy_status: str = "unlisted",
    category_id: str = "22",
    publish_at: str = "",
    made_for_kids: bool = False,
    dry_run: bool = False,
    force: bool = False,
    transport: TransportFn = default_transport,
) -> UploadResult:
    """Upload one rendered job directory to YouTube Shorts with receipt idempotency."""
    pack_path = job_output_dir / "publish_pack.json"
    if not pack_path.exists():
        raise FileNotFoundError(f"publish_pack.json not found in {job_output_dir}")

    pack = json.loads(pack_path.read_text(encoding="utf-8"))
    job_id = str(pack.get("job_id") or job_output_dir.name)
    video_path = _resolve_video_path(job_output_dir, pack)
    receipt_path = job_output_dir / "upload_receipt.json"

    if receipt_path.exists() and not force:
        existing = json.loads(receipt_path.read_text(encoding="utf-8"))
        existing_id = str(existing.get("video_id", "")).strip()
        if existing_id:
            return UploadResult(
                job_id=job_id,
                status="skipped_existing",
                video_path=str(video_path),
                video_id=existing_id,
                youtube_url=str(existing.get("youtube_url", f"https://youtube.com/shorts/{existing_id}")),
                studio_url=str(existing.get("studio_url", f"https://studio.youtube.com/video/{existing_id}/edit")),
                privacy_status=str(existing.get("privacy_status", "")),
                receipt_path=str(receipt_path),
            )

    metadata = build_video_metadata(
        pack,
        privacy_status=privacy_status,
        category_id=category_id,
        publish_at=publish_at,
        made_for_kids=made_for_kids,
    )
    if dry_run:
        return UploadResult(
            job_id=job_id,
            status="dry_run",
            video_path=str(video_path),
            privacy_status=privacy_status,
            metadata=metadata,
        )

    access_token = ensure_valid_access_token(
        client_secret_path=client_secret_path,
        token_path=token_path,
        transport=transport,
    )
    video_bytes = video_path.read_bytes()
    meta_bytes = json.dumps(metadata, ensure_ascii=False).encode("utf-8")

    init_resp = transport(
        "POST",
        YOUTUBE_RESUMABLE_ENDPOINT,
        {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(len(video_bytes)),
            "X-Upload-Content-Type": "video/mp4",
        },
        meta_bytes,
    )
    if init_resp.status not in (200, 201):
        raise RuntimeError(
            f"YouTube upload session init failed ({init_resp.status}): "
            f"{init_resp.body.decode('utf-8', 'replace')}"
        )
    upload_url = init_resp.headers.get("location", "").strip()
    if not upload_url:
        raise RuntimeError("YouTube upload session init succeeded without a Location header.")

    put_resp = transport(
        "PUT",
        upload_url,
        {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "video/mp4",
            "Content-Length": str(len(video_bytes)),
        },
        video_bytes,
    )
    if put_resp.status not in (200, 201):
        raise RuntimeError(
            f"YouTube video binary upload failed ({put_resp.status}): "
            f"{put_resp.body.decode('utf-8', 'replace')}"
        )
    created = json.loads(put_resp.body.decode("utf-8"))
    video_id = str(created.get("id", "")).strip()
    if not video_id:
        raise RuntimeError("YouTube upload response missing video id.")

    youtube_url = f"https://youtube.com/shorts/{video_id}"
    studio_url = f"https://studio.youtube.com/video/{video_id}/edit"
    receipt = {
        "job_id": job_id,
        "video_id": video_id,
        "youtube_url": youtube_url,
        "studio_url": studio_url,
        "privacy_status": privacy_status,
        "title": metadata["snippet"]["title"],
        "video_file": str(video_path),
        "uploaded_at": datetime.now(UTC).isoformat(),
    }
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return UploadResult(
        job_id=job_id,
        status="uploaded",
        video_path=str(video_path),
        video_id=video_id,
        youtube_url=youtube_url,
        studio_url=studio_url,
        privacy_status=privacy_status,
        receipt_path=str(receipt_path),
        metadata=metadata,
    )


def discover_uploadable_job_dirs(target: Path) -> list[Path]:
    """Resolve either a single job output dir or a root outputs/ directory."""
    if (target / "publish_pack.json").exists():
        return [target]
    if target.is_dir():
        return sorted(p.parent for p in target.glob("*/publish_pack.json"))
    raise FileNotFoundError(f"Upload target not found: {target}")


def upload_youtube_batch(
    target: Path,
    *,
    limit: int = 5,
    client_secret_path: Path = DEFAULT_CLIENT_SECRET_PATH,
    token_path: Path = DEFAULT_TOKEN_PATH,
    privacy_status: str = "unlisted",
    category_id: str = "22",
    publish_at: str = "",
    made_for_kids: bool = False,
    dry_run: bool = False,
    force: bool = False,
    transport: TransportFn = default_transport,
) -> list[UploadResult]:
    """Upload up to `limit` rendered Shorts (protects daily 10,000-unit free API quota)."""
    dirs = discover_uploadable_job_dirs(target)
    results: list[UploadResult] = []
    attempted_uploads = 0

    for job_dir in dirs:
        if limit > 0 and attempted_uploads >= limit:
            break
        try:
            res = upload_youtube_short(
                job_dir,
                client_secret_path=client_secret_path,
                token_path=token_path,
                privacy_status=privacy_status,
                category_id=category_id,
                publish_at=publish_at,
                made_for_kids=made_for_kids,
                dry_run=dry_run,
                force=force,
                transport=transport,
            )
            results.append(res)
            if res.status in ("uploaded", "dry_run"):
                attempted_uploads += 1
        except (ValueError, OSError, RuntimeError) as exc:
            results.append(
                UploadResult(
                    job_id=job_dir.name,
                    status="failed",
                    video_path="",
                    error=str(exc),
                )
            )
            attempted_uploads += 1
    return results
