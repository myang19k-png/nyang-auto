"""Tests for dynamic karaoke ASS subtitle generation."""

from __future__ import annotations

from nyang_auto.lyrics_ass import (
    build_karaoke_text,
    escape_ass_text,
    format_ass_time,
    generate_ass_content,
    hex_to_ass_color,
)
from nyang_auto.schema import LyricLine, WordTiming, parse_job_plan


def test_hex_to_ass_color_converts_bgr_order() -> None:
    assert hex_to_ass_color("#FFE600") == "&H0000E6FF"
    assert hex_to_ass_color("#00F5D4", alpha=0x40) == "&H40D4F500"


def test_format_ass_time() -> None:
    assert format_ass_time(0.0) == "0:00:00.00"
    assert format_ass_time(65.346) == "0:01:05.35"


def test_escape_ass_text_escapes_braces() -> None:
    assert escape_ass_text("{tag}\nline2") == r"\{tag\}\Nline2"


def test_karaoke_uses_explicit_word_timings_when_present() -> None:
    line = LyricLine(
        text="Hello world",
        start_sec=1.0,
        end_sec=2.5,
        words=(
            WordTiming("Hello", 1.0, 1.6),
            WordTiming("world", 1.8, 2.5),
        ),
    )
    out = build_karaoke_text(line)
    assert r"{\kf60}Hello " in out
    assert r"{\k20}{\kf70}world" in out


def test_generate_ass_contains_karaoke_and_disclosure() -> None:
    plan = parse_job_plan(
        {
            "job_id": "ass_smoke",
            "locale": "ko-KR",
            "product": {
                "name": "테스트 상품",
                "short_name": "테스트템",
                "affiliate_url": "https://example.com/ko",
                "program": "coupang",
            },
            "audio": {"bpm": 120, "duration_sec": 5.0},
            "publish": {"title": "제목", "caption": "설명"},
            "lyrics": [
                {"text": "첫 번째 훅 가사", "start_sec": 0.5, "end_sec": 2.4},
                {"text": "두 번째 훅 가사", "start_sec": 2.5, "end_sec": 4.5},
            ],
        }
    )
    ass = generate_ass_content(plan)
    assert "PlayResX: 1080" in ass
    assert "PlayResY: 1920" in ass
    assert r"{\kf" in ass
    assert "쿠팡 파트너스" in ass
    assert "Style: LyricNext" in ass
