"""Tests for JobPlan validation and mandatory affiliate disclosure invariants."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from nyang_auto.schema import parse_job_plan


def _minimal_plan(locale: str = "en-US", program: str = "later") -> dict[str, Any]:
    return {
        "job_id": "test_job",
        "locale": locale,
        "product": {
            "name": "Demo Widget",
            "short_name": "Demo Widget",
            "affiliate_url": "https://example.com/item",
            "program": program,
        },
        "audio": {"bpm": 120, "duration_sec": 6.0},
        "publish": {"title": "Great Widget", "caption": "Check this out"},
        "lyrics": [{"text": "Hook line one", "start_sec": 0.5, "end_sec": 3.0}],
    }


def test_en_us_later_resolves_ftc_disclosure() -> None:
    plan = parse_job_plan(_minimal_plan("en-US", "later"))
    assert "affiliate" in plan.resolved_disclosure().lower()
    assert plan.resolved_cta()


def test_ko_kr_coupang_resolves_mandatory_notice() -> None:
    plan = parse_job_plan(_minimal_plan("ko-KR", "coupang"))
    assert "쿠팡 파트너스" in plan.resolved_disclosure()
    assert "수수료" in plan.resolved_disclosure()


def test_rejects_invalid_locale() -> None:
    raw = _minimal_plan("ja-JP", "custom")
    with pytest.raises(ValueError, match="Unsupported locale"):
        parse_job_plan(raw)


def test_rejects_invalid_lyric_timing() -> None:
    raw = copy.deepcopy(_minimal_plan())
    raw["lyrics"] = [{"text": "Bad", "start_sec": 4.0, "end_sec": 2.0}]
    with pytest.raises(ValueError, match="invalid timing"):
        parse_job_plan(raw)
