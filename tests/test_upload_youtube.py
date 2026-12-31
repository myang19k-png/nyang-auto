"""Unit tests for pure-stdlib YouTube Shorts OAuth2 & resumable uploader."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from nyang_auto.cli import main as cli_main
from nyang_auto.upload_youtube import (
    HttpResponse,
    build_video_metadata,
    upload_youtube_batch,
    upload_youtube_short,
)


def _create_fake_job_output(root: Path, job_id: str, locale: str = "ko-KR") -> Path:
    job_dir = root / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    video_path = job_dir / f"{job_id}.mp4"
    video_path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 64)
    pack = {
        "job_id": job_id,
        "locale": locale,
        "video_file": str(video_path),
        "product": {"name": "Sample Product"},
        "platforms": {
            "youtube_shorts": {
                "title": "집사 필수템 고양이 정수기 추천" if locale == "ko-KR" else "Desk Light Bar Hook",
                "description": "설명 본문입니다.\n\n#고양이정수기 #집사템"
                if locale == "ko-KR"
                else "Clean desk setup.\n\n#desksetup #led",
            }
        },
    }
    (job_dir / "publish_pack.json").write_text(
        json.dumps(pack, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return job_dir


def _write_dummy_oauth_files(tmp_path: Path, expired: bool = False) -> tuple[Path, Path]:
    client_secret = tmp_path / "youtube_client_secret.json"
    token_path = tmp_path / "youtube_token.json"
    client_secret.write_text(
        json.dumps(
            {
                "installed": {
                    "client_id": "test-client-id.example",
                    "client_secret": "test-client-secret-placeholder",
                    "auth_uri": "https://accounts.google.com/o/oauth2/v2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
        ),
        encoding="utf-8",
    )
    token_path.write_text(
        json.dumps(
            {
                "access_token": "old-access-placeholder",
                "refresh_token": "refresh-placeholder",
                "expires_at": int(time.time()) - 10 if expired else int(time.time()) + 3600,
            }
        ),
        encoding="utf-8",
    )
    return client_secret, token_path


def test_build_video_metadata_adds_shorts_tag_and_extracts_hashtags() -> None:
    pack = {
        "job_id": "ko_item",
        "locale": "ko-KR",
        "platforms": {
            "youtube_shorts": {
                "title": "초저소음 고양이 정수기",
                "description": "링크는 프로필에!\n#고양이정수기 #집사템",
            }
        },
    }
    meta = build_video_metadata(pack, privacy_status="unlisted")
    assert meta["snippet"]["defaultLanguage"] == "ko"
    assert "#Shorts" in meta["snippet"]["description"]
    assert meta["snippet"]["tags"] == ["고양이정수기", "집사템", "Shorts"]
    assert meta["status"]["privacyStatus"] == "unlisted"
    assert meta["status"]["selfDeclaredMadeForKids"] is False


def test_build_video_metadata_rejects_publish_at_unless_private() -> None:
    pack = {"job_id": "en_item", "locale": "en-US", "platforms": {"youtube_shorts": {"title": "T", "description": "D"}}}
    with pytest.raises(ValueError, match="privacy_status='private'"):
        build_video_metadata(pack, privacy_status="unlisted", publish_at="2027-01-02T09:00:00Z")

    scheduled = build_video_metadata(pack, privacy_status="private", publish_at="2027-01-02T09:00:00Z")
    assert scheduled["status"]["publishAt"] == "2027-01-02T09:00:00Z"


def test_upload_youtube_short_dry_run_requires_no_auth(tmp_path: Path) -> None:
    job_dir = _create_fake_job_output(tmp_path, "job_dry", locale="en-US")
    res = upload_youtube_short(job_dir, dry_run=True)
    assert res.status == "dry_run"
    assert res.metadata is not None
    assert res.metadata["snippet"]["defaultLanguage"] == "en"
    assert not (job_dir / "upload_receipt.json").exists()


def test_upload_refreshes_token_uploads_and_prevents_duplicates(tmp_path: Path) -> None:
    job_dir = _create_fake_job_output(tmp_path, "job_live", locale="ko-KR")
    client_secret, token_path = _write_dummy_oauth_files(tmp_path, expired=True)
    calls: list[tuple[str, str]] = []

    def fake_transport(method: str, url: str, headers: dict[str, str], body: bytes | None) -> HttpResponse:
        calls.append((method, url))
        if "oauth2.googleapis.com/token" in url:
            return HttpResponse(
                status=200,
                headers={"content-type": "application/json"},
                body=json.dumps({"access_token": "fresh-access-placeholder", "expires_in": 3600}).encode(),
            )
        if "uploadType=resumable" in url:
            assert headers["Authorization"] == "Bearer fresh-access-placeholder"
            assert headers["X-Upload-Content-Type"] == "video/mp4"
            return HttpResponse(
                status=200,
                headers={"location": "https://upload.example.test/session/abc"},
                body=b"",
            )
        if url == "https://upload.example.test/session/abc":
            assert method == "PUT"
            assert body and body.startswith(b"\x00\x00\x00\x18ftypmp42")
            return HttpResponse(
                status=200,
                headers={"content-type": "application/json"},
                body=json.dumps({"id": "YTVID123456"}).encode(),
            )
        raise AssertionError(f"Unexpected URL: {method} {url}")

    first = upload_youtube_short(
        job_dir,
        client_secret_path=client_secret,
        token_path=token_path,
        privacy_status="unlisted",
        transport=fake_transport,
    )
    assert first.status == "uploaded"
    assert first.video_id == "YTVID123456"
    assert first.youtube_url == "https://youtube.com/shorts/YTVID123456"
    assert (job_dir / "upload_receipt.json").exists()
    assert len(calls) == 3

    # Token file should have been updated with refreshed access_token
    saved_token = json.loads(token_path.read_text(encoding="utf-8"))
    assert saved_token["access_token"] == "fresh-access-placeholder"

    # Re-running without force skips duplicate upload without hitting network
    second = upload_youtube_short(
        job_dir,
        client_secret_path=client_secret,
        token_path=token_path,
        transport=fake_transport,
    )
    assert second.status == "skipped_existing"
    assert second.video_id == "YTVID123456"
    assert len(calls) == 3


def test_upload_youtube_batch_respects_limit_and_cli_dry_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _create_fake_job_output(tmp_path, "a_job", locale="en-US")
    _create_fake_job_output(tmp_path, "b_job", locale="ko-KR")
    _create_fake_job_output(tmp_path, "c_job", locale="ko-KR")

    results = upload_youtube_batch(tmp_path, limit=2, dry_run=True)
    assert len(results) == 2
    assert [r.job_id for r in results] == ["a_job", "b_job"]

    rc = cli_main(["upload-youtube", str(tmp_path), "--dry-run", "--limit", "1"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["count"] == 1
    assert out["items"][0]["status"] == "dry_run"
