"""End-to-end smoke test verifying 9:16 video rendering with ffmpeg + ffprobe."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from nyang_auto.renderer import probe_video, render_job
from nyang_auto.schema import parse_job_plan


def test_render_job_produces_valid_9_16_mp4_and_publish_pack(tmp_path: Path) -> None:
    plan = parse_job_plan(
        {
            "job_id": "smoke_9_16",
            "locale": "en-US",
            "product": {
                "name": "Pocket Espresso Maker",
                "short_name": "Pocket Espresso",
                "affiliate_url": "https://example.com/espresso",
                "program": "amazon",
                "price_text": "$49",
            },
            "audio": {"bpm": 120, "duration_sec": 3.0},
            "visual": {"width": 540, "height": 960, "fps": 24},
            "publish": {
                "title": "Coffee anywhere in 30 seconds",
                "caption": "No outlet needed.",
                "hashtags": ["coffee", "gadgets"],
            },
            "lyrics": [
                {"text": "Fresh espresso anywhere you go", "start_sec": 0.2, "end_sec": 1.5},
                {"text": "Tap the bio link to get it now", "start_sec": 1.6, "end_sec": 2.9},
            ],
        }
    )

    artifacts = render_job(plan, output_dir=tmp_path, hub_base_url="https://links.example.com")
    assert artifacts.video_path.exists()
    assert artifacts.video_path.stat().st_size > 10_000
    assert artifacts.ass_path.exists()
    assert artifacts.publish_pack_path.exists()

    probe = probe_video(artifacts.video_path)
    streams = probe["streams"]
    video_streams = [s for s in streams if s["codec_type"] == "video"]
    audio_streams = [s for s in streams if s["codec_type"] == "audio"]
    assert len(video_streams) == 1
    assert len(audio_streams) == 1
    assert video_streams[0]["width"] == 540
    assert video_streams[0]["height"] == 960

    pack = json.loads(artifacts.publish_pack_path.read_text(encoding="utf-8"))
    assert "Amazon Associate" in pack["disclosure"]
    assert "https://links.example.com/p/smoke_9_16" in pack["platforms"]["x"]["text"]


def test_render_job_with_background_image_ken_burns(tmp_path: Path) -> None:
    bg_path = tmp_path / "bg.png"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x1e2a4a:s=540x960:d=1",
            "-frames:v",
            "1",
            str(bg_path),
        ],
        check=True,
    )
    plan = parse_job_plan(
        {
            "job_id": "smoke_bg_img",
            "locale": "ko-KR",
            "product": {
                "name": "테스트 상품",
                "short_name": "테스트 상품",
                "affiliate_url": "https://example.com/ko",
                "program": "coupang",
            },
            "audio": {"bpm": 124, "duration_sec": 2.0},
            "visual": {
                "width": 540,
                "height": 960,
                "fps": 24,
                "background_image": str(bg_path),
            },
            "publish": {"title": "제목", "caption": "설명"},
            "lyrics": [{"text": "이미지 배경 테스트", "start_sec": 0.2, "end_sec": 1.8}],
        }
    )

    artifacts = render_job(plan, output_dir=tmp_path)
    probe = probe_video(artifacts.video_path)
    video_streams = [s for s in probe["streams"] if s["codec_type"] == "video"]
    assert video_streams[0]["width"] == 540
    assert video_streams[0]["height"] == 960

