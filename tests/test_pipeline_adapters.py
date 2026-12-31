"""Unit tests for ACE-Step and stable-ts pipeline adapters."""

from __future__ import annotations

from nyang_auto.align_lyrics import AlignedWord, detect_alignment_warnings, map_words_to_lines
from nyang_auto.music_acestep import (
    format_acestep_lyrics,
    resolve_thinking_mode,
    resolve_vocal_language,
)
from nyang_auto.schema import parse_job_plan


def test_vocal_language_and_lyrics_formatting() -> None:
    plan = parse_job_plan(
        {
            "job_id": "ko_song",
            "locale": "ko-KR",
            "product": {
                "name": "냥정수기",
                "short_name": "냥정수기",
                "affiliate_url": "https://example.com",
                "program": "coupang",
            },
            "audio": {"bpm": 124, "duration_sec": 12.0},
            "publish": {"title": "제목", "caption": "설명"},
            "lyrics": [
                {"text": "첫 줄 가사", "start_sec": 0.5, "end_sec": 3.0},
                {"text": "둘째 줄 가사", "start_sec": 3.2, "end_sec": 6.0},
            ],
        }
    )
    assert resolve_vocal_language(plan.locale) == "ko"
    formatted = format_acestep_lyrics(plan)
    assert formatted.startswith("[Chorus]\n")
    assert "첫 줄 가사\n둘째 줄 가사" in formatted


def test_map_words_to_lines_preserves_word_timings() -> None:
    lines = ["Late night glow", "Clip it on top"]
    aligned = [
        AlignedWord("Late", 0.5, 0.9),
        AlignedWord("night", 0.9, 1.3),
        AlignedWord("glow", 1.3, 1.8),
        AlignedWord("Clip", 2.1, 2.4),
        AlignedWord("it", 2.4, 2.6),
        AlignedWord("on", 2.6, 2.8),
        AlignedWord("top", 2.8, 3.2),
    ]
    mapped = map_words_to_lines(lines, aligned, total_duration_sec=5.0)
    assert len(mapped) == 2
    assert mapped[0]["start_sec"] == 0.5
    assert mapped[0]["end_sec"] == 1.8
    assert len(mapped[0]["words"]) == 3
    assert mapped[1]["start_sec"] == 2.1
    assert mapped[1]["words"][0]["text"] == "Clip"


def test_map_words_to_lines_handles_empty_alignment_gracefully() -> None:
    mapped = map_words_to_lines(["Line A", "Line B"], [], total_duration_sec=6.0)
    assert len(mapped) == 2
    assert mapped[0]["start_sec"] < mapped[0]["end_sec"] < mapped[1]["end_sec"]


def test_four_lines_split_into_verse_and_chorus_and_warning_detector() -> None:
    plan = parse_job_plan(
        {
            "job_id": "ko_four",
            "locale": "ko-KR",
            "product": {
                "name": "테스트",
                "short_name": "테스트",
                "affiliate_url": "https://example.com",
                "program": "coupang",
            },
            "audio": {"bpm": 124, "duration_sec": 18.0},
            "publish": {"title": "제목", "caption": "설명"},
            "lyrics": [
                {"text": "1번 가사", "start_sec": 0.5, "end_sec": 4.0},
                {"text": "2번 가사", "start_sec": 4.2, "end_sec": 8.0},
                {"text": "3번 가사", "start_sec": 8.2, "end_sec": 12.0},
                {"text": "4번 가사", "start_sec": 12.2, "end_sec": 16.0},
            ],
        }
    )
    formatted = format_acestep_lyrics(plan)
    assert "[Verse]\n1번 가사\n2번 가사" in formatted
    assert "[Chorus]\n3번 가사\n4번 가사" in formatted

    warnings = detect_alignment_warnings(
        [
            {"text": "정상", "start_sec": 0.5, "end_sec": 3.5},
            {"text": "밀림", "start_sec": 18.0, "end_sec": 18.3},
        ],
        total_duration_sec=18.0,
    )
    assert len(warnings) == 1
    assert "clamped near track end" in warnings[0]


def test_resolve_thinking_mode_auto_enables_korean() -> None:
    assert resolve_thinking_mode("ko-KR", None) is True
    assert resolve_thinking_mode("en-US", None) is False
    assert resolve_thinking_mode("ko-KR", False) is False
    assert resolve_thinking_mode("en-US", True) is True


