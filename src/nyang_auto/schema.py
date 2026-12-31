"""Single Source of Truth for job plans, locale policies, and affiliate disclosures."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

Locale = Literal["en-US", "ko-KR"]
AffiliateProgram = Literal["later", "amazon", "impact", "coupang", "naver", "custom"]

SUPPORTED_LOCALES: tuple[Locale, ...] = ("en-US", "ko-KR")
DEFAULT_RESOLUTION: tuple[int, int] = (1080, 1920)
DEFAULT_FPS: int = 30
DEFAULT_FONT_NAME: str = "Noto Sans CJK KR"


@dataclass(frozen=True)
class LocalePolicy:
    """Canonical locale defaults and mandatory legal disclosures."""

    locale: Locale
    default_badge: str
    default_cta: str
    default_disclosure: str
    program_disclosures: dict[str, str]


LOCALE_POLICIES: dict[Locale, LocalePolicy] = {
    "en-US": LocalePolicy(
        locale="en-US",
        default_badge="TRENDING FIND",
        default_cta="Check out the link in bio",
        default_disclosure="Ad / Affiliate link: I may earn a commission at no extra cost to you.",
        program_disclosures={
            "amazon": "As an Amazon Associate I earn from qualifying purchases.",
            "later": "Ad / Contains affiliate links — I may earn a commission if you shop.",
            "impact": "Ad / Contains affiliate links — I may earn a commission if you shop.",
        },
    ),
    "ko-KR": LocalePolicy(
        locale="ko-KR",
        default_badge="요즘 핫템",
        default_cta="프로필 링크에서 확인하세요",
        default_disclosure="제휴 링크가 포함되어 있으며 구매 시 수수료를 받을 수 있습니다.",
        program_disclosures={
            "coupang": "이 영상은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.",
            "naver": "이 영상은 쇼핑 커넥트 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.",
        },
    ),
}


@dataclass(frozen=True)
class WordTiming:
    text: str
    start_sec: float
    end_sec: float


@dataclass(frozen=True)
class LyricLine:
    text: str
    start_sec: float
    end_sec: float
    words: tuple[WordTiming, ...] = ()


@dataclass(frozen=True)
class ProductInfo:
    name: str
    short_name: str
    affiliate_url: str
    program: AffiliateProgram = "custom"
    price_text: str = ""
    hook_badge: str = ""
    hub_slug: str = ""
    highlights: tuple[str, ...] = ()


@dataclass(frozen=True)
class AudioSpec:
    bpm: int = 124
    duration_sec: float = 20.0
    style_prompt: str = "upbeat catchy synth-pop, energetic hook, clear vocals"
    audio_path: str | None = None
    key_root_hz: float = 261.63  # C4 default for demo synth


@dataclass(frozen=True)
class VisualSpec:
    width: int = DEFAULT_RESOLUTION[0]
    height: int = DEFAULT_RESOLUTION[1]
    fps: int = DEFAULT_FPS
    font_name: str = DEFAULT_FONT_NAME
    accent_hex: str = "#FFE600"
    secondary_hex: str = "#00F5D4"
    background_image: str | None = None
    product_image: str | None = None
    cta_text: str = ""


@dataclass(frozen=True)
class PublishSpec:
    title: str
    caption: str
    hashtags: tuple[str, ...] = ()
    platforms: tuple[str, ...] = ("youtube_shorts", "instagram_reels", "tiktok", "x")
    disclosure_override: str = ""


@dataclass(frozen=True)
class JobPlan:
    job_id: str
    locale: Locale
    product: ProductInfo
    audio: AudioSpec
    visual: VisualSpec
    publish: PublishSpec
    lyrics: tuple[LyricLine, ...] = field(default_factory=tuple)

    def resolved_badge(self) -> str:
        return self.product.hook_badge or LOCALE_POLICIES[self.locale].default_badge

    def resolved_cta(self) -> str:
        return self.visual.cta_text or LOCALE_POLICIES[self.locale].default_cta

    def resolved_disclosure(self) -> str:
        if self.publish.disclosure_override.strip():
            return self.publish.disclosure_override.strip()
        policy = LOCALE_POLICIES[self.locale]
        return policy.program_disclosures.get(self.product.program, policy.default_disclosure)


def _require_non_empty(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"'{field_name}' must be a non-empty string")
    return cleaned


def parse_job_plan(data: dict[str, Any]) -> JobPlan:
    """Validate raw JSON dict into a strongly typed JobPlan."""
    job_id = _require_non_empty(str(data.get("job_id", "")), "job_id")
    locale = str(data.get("locale", ""))
    if locale not in LOCALE_POLICIES:
        raise ValueError(f"Unsupported locale '{locale}'. Expected one of {SUPPORTED_LOCALES}")

    raw_product = data.get("product") or {}
    product = ProductInfo(
        name=_require_non_empty(str(raw_product.get("name", "")), "product.name"),
        short_name=_require_non_empty(
            str(raw_product.get("short_name", raw_product.get("name", ""))),
            "product.short_name",
        ),
        affiliate_url=_require_non_empty(
            str(raw_product.get("affiliate_url", "")),
            "product.affiliate_url",
        ),
        program=raw_product.get("program", "custom"),
        price_text=str(raw_product.get("price_text", "")),
        hook_badge=str(raw_product.get("hook_badge", "")),
        hub_slug=str(raw_product.get("hub_slug", job_id)),
        highlights=tuple(str(item) for item in raw_product.get("highlights", [])),
    )

    raw_audio = data.get("audio") or {}
    duration_sec = float(raw_audio.get("duration_sec", 20.0))
    bpm = int(raw_audio.get("bpm", 124))
    if duration_sec <= 1.0 or duration_sec > 180.0:
        raise ValueError("audio.duration_sec must be between 1 and 180 seconds")
    if bpm < 60 or bpm > 220:
        raise ValueError("audio.bpm must be between 60 and 220")
    audio = AudioSpec(
        bpm=bpm,
        duration_sec=duration_sec,
        style_prompt=str(raw_audio.get("style_prompt", AudioSpec.style_prompt)),
        audio_path=raw_audio.get("audio_path") or None,
        key_root_hz=float(raw_audio.get("key_root_hz", 261.63)),
    )

    raw_visual = data.get("visual") or {}
    visual = VisualSpec(
        width=int(raw_visual.get("width", DEFAULT_RESOLUTION[0])),
        height=int(raw_visual.get("height", DEFAULT_RESOLUTION[1])),
        fps=int(raw_visual.get("fps", DEFAULT_FPS)),
        font_name=str(raw_visual.get("font_name", DEFAULT_FONT_NAME)),
        accent_hex=str(raw_visual.get("accent_hex", "#FFE600")),
        secondary_hex=str(raw_visual.get("secondary_hex", "#00F5D4")),
        background_image=raw_visual.get("background_image") or None,
        product_image=raw_visual.get("product_image") or None,
        cta_text=str(raw_visual.get("cta_text", "")),
    )

    raw_publish = data.get("publish") or {}
    publish = PublishSpec(
        title=_require_non_empty(str(raw_publish.get("title", "")), "publish.title"),
        caption=_require_non_empty(str(raw_publish.get("caption", "")), "publish.caption"),
        hashtags=tuple(str(tag) for tag in raw_publish.get("hashtags", [])),
        platforms=tuple(
            str(p) for p in raw_publish.get("platforms", PublishSpec.platforms)
        ),
        disclosure_override=str(raw_publish.get("disclosure_override", "")),
    )

    raw_lyrics = data.get("lyrics") or []
    if not raw_lyrics:
        raise ValueError("lyrics must contain at least one timed line")

    lyrics_list: list[LyricLine] = []
    for idx, item in enumerate(raw_lyrics):
        text = _require_non_empty(str(item.get("text", "")), f"lyrics[{idx}].text")
        start = float(item["start_sec"])
        end = float(item["end_sec"])
        if start < 0 or end <= start:
            raise ValueError(f"lyrics[{idx}] has invalid timing: {start}..{end}")
        words = tuple(
            WordTiming(
                text=str(w["text"]),
                start_sec=float(w["start_sec"]),
                end_sec=float(w["end_sec"]),
            )
            for w in item.get("words", [])
        )
        lyrics_list.append(LyricLine(text=text, start_sec=start, end_sec=end, words=words))

    lyrics_list.sort(key=lambda line: line.start_sec)
    return JobPlan(
        job_id=job_id,
        locale=locale,  # type: ignore[arg-type]
        product=product,
        audio=audio,
        visual=visual,
        publish=publish,
        lyrics=tuple(lyrics_list),
    )


def load_job_plan(path: Path) -> JobPlan:
    with path.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)
    return parse_job_plan(raw)
