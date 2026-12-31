"""Tests for static bio link hub builder."""

from __future__ import annotations

import json
from pathlib import Path

from nyang_auto.hub_builder import build_bio_hub


def test_build_bio_hub_generates_index_redirects_and_slug_pages(tmp_path: Path) -> None:
    jobs_dir = tmp_path / "jobs"
    for job_id, locale, slug, program in (
        ("en_item", "en-US", "glow-bar", "later"),
        ("ko_item", "ko-KR", "cat-bowl", "coupang"),
    ):
        jdir = jobs_dir / job_id
        jdir.mkdir(parents=True)
        (jdir / "bg.jpg").write_bytes(b"fake-jpg")
        plan = {
            "job_id": job_id,
            "locale": locale,
            "product": {
                "name": f"Name {job_id}",
                "short_name": f"Short {job_id}",
                "affiliate_url": f"https://aff.example.com/{slug}",
                "program": program,
                "price_text": "$29" if locale == "en-US" else "29,000원",
                "hub_slug": slug,
            },
            "audio": {"bpm": 124, "duration_sec": 12.0},
            "visual": {"background_image": "bg.jpg"},
            "publish": {"title": "Title", "caption": "Caption"},
            "lyrics": [{"text": "Line 1", "start_sec": 0.4, "end_sec": 4.0}],
        }
        (jdir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")

    site_dir = tmp_path / "site"
    res = build_bio_hub(source=jobs_dir, site_dir=site_dir)

    assert res.item_count == 2
    assert res.index_path.exists()
    assert res.redirects_path.exists()
    assert res.manifest_path.exists()

    index_text = res.index_path.read_text(encoding="utf-8")
    assert '<meta name="color-scheme" content="light dark">' in index_text
    assert 'href="./p/glow-bar/"' in index_text
    assert 'href="./p/cat-bowl/"' in index_text
    assert "쿠팡 파트너스" in index_text
    assert (site_dir / "assets" / "glow-bar.jpg").exists()

    redirects = res.redirects_path.read_text(encoding="utf-8")
    assert "/p/glow-bar https://aff.example.com/glow-bar 302" in redirects
    assert "/p/cat-bowl https://aff.example.com/cat-bowl 302" in redirects

    slug_page = (site_dir / "p" / "cat-bowl" / "index.html").read_text(encoding="utf-8")
    assert "https://aff.example.com/cat-bowl" in slug_page
    assert "쿠팡 파트너스" in slug_page
