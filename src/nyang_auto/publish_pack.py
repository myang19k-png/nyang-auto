"""Build platform-ready publish packages with mandatory disclosures and link-hub routing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from nyang_auto.schema import JobPlan


def _format_hashtags(tags: tuple[str, ...]) -> str:
    cleaned = [tag if tag.startswith("#") else f"#{tag}" for tag in tags if tag.strip()]
    return " ".join(cleaned)


def build_publish_pack(plan: JobPlan, video_path: Path, hub_base_url: str = "") -> dict[str, Any]:
    """Generate per-platform copy respecting external-link realities."""
    disclosure = plan.resolved_disclosure()
    cta = plan.resolved_cta()
    hashtags = _format_hashtags(plan.publish.hashtags)
    hub_link = (
        f"{hub_base_url.rstrip('/')}/p/{plan.product.hub_slug}"
        if hub_base_url.strip()
        else plan.product.affiliate_url
    )

    base_body = f"{plan.publish.caption}\n\n{cta}\n{disclosure}"
    if hashtags:
        base_body = f"{base_body}\n\n{hashtags}"

    platforms_payload: dict[str, dict[str, str]] = {}
    for platform in plan.publish.platforms:
        if platform == "youtube_shorts":
            platforms_payload[platform] = {
                "title": plan.publish.title[:100],
                "description": f"{base_body}\n\nLink: {hub_link}",
                "link_strategy": "Use channel profile bio link or Shorts related-video link (Shorts description links are non-clickable).",
            }
        elif platform == "instagram_reels":
            platforms_payload[platform] = {
                "caption": base_body,
                "link_strategy": "Route viewers to profile bio hub link or keyword-triggered DM.",
                "bio_target_url": hub_link,
            }
        elif platform == "tiktok":
            platforms_payload[platform] = {
                "caption": base_body,
                "link_strategy": "Use profile bio hub link (clickable once account eligibility is met).",
                "bio_target_url": hub_link,
            }
        elif platform == "x":
            tweet = f"{plan.publish.title}\n{cta}: {hub_link}\n{disclosure}"
            if hashtags and len(tweet) + len(hashtags) + 1 <= 280:
                tweet = f"{tweet}\n{hashtags}"
            platforms_payload[platform] = {
                "text": tweet[:280],
                "link_strategy": "Direct clickable link in post or reply thread.",
            }
        else:
            platforms_payload[platform] = {
                "title": plan.publish.title,
                "body": f"{base_body}\n{hub_link}",
            }

    return {
        "job_id": plan.job_id,
        "locale": plan.locale,
        "video_file": str(video_path),
        "product": {
            "name": plan.product.name,
            "short_name": plan.product.short_name,
            "program": plan.product.program,
            "affiliate_url": plan.product.affiliate_url,
            "hub_slug": plan.product.hub_slug,
            "price_text": plan.product.price_text,
        },
        "disclosure": disclosure,
        "platforms": platforms_payload,
    }


def write_publish_pack(
    plan: JobPlan,
    video_path: Path,
    output_path: Path,
    hub_base_url: str = "",
) -> Path:
    pack = build_publish_pack(plan, video_path=video_path, hub_base_url=hub_base_url)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return output_path
