"""CSV-backed affiliate product inbox for automated job queue staging and deduplication."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nyang_auto.schema import SUPPORTED_LOCALES, load_job_plan

DEFAULT_INBOX_PATH = Path("jobs/affiliate_inbox.csv")
INBOX_COLUMNS = (
    "status",
    "job_id",
    "locale",
    "program",
    "product_name",
    "short_name",
    "price_text",
    "hook_badge",
    "affiliate_url",
    "hub_slug",
    "highlights",
    "lyrics",
    "style_prompt",
    "title",
    "caption",
    "hashtags",
)
SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class ExistingCatalog:
    job_ids: set[str]
    hub_slugs: set[str]
    affiliate_urls: set[str]
    product_names: set[str]


@dataclass(frozen=True)
class StageResult:
    staged_jobs: list[str]
    skipped_duplicates: list[str]
    remaining_pending: int


def _normalize_url(url: str) -> str:
    return url.strip().rstrip("/").lower()


def _normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())


def slugify(text: str, fallback: str = "item") -> str:
    ascii_only = text.lower().encode("ascii", "ignore").decode("ascii")
    cleaned = SLUG_CLEAN_RE.sub("-", ascii_only).strip("-")
    if not cleaned:
        # Deterministic short hash for pure non-ASCII product names (e.g., Korean)
        code = sum((idx + 1) * ord(ch) for idx, ch in enumerate(text.strip())) % 100000
        return f"{fallback}-{code:05d}"
    return cleaned[:40].strip("-") or fallback


def load_existing_catalog(jobs_dir: Path) -> ExistingCatalog:
    job_ids: set[str] = set()
    hub_slugs: set[str] = set()
    affiliate_urls: set[str] = set()
    product_names: set[str] = set()

    if not jobs_dir.exists():
        return ExistingCatalog(job_ids, hub_slugs, affiliate_urls, product_names)

    for plan_file in sorted(jobs_dir.glob("*/plan.json")):
        try:
            plan = load_job_plan(plan_file)
        except (ValueError, OSError):
            continue
        job_ids.add(plan.job_id)
        hub_slugs.add(plan.product.hub_slug.lower())
        affiliate_urls.add(_normalize_url(plan.product.affiliate_url))
        product_names.add(_normalize_name(plan.product.name))
    return ExistingCatalog(job_ids, hub_slugs, affiliate_urls, product_names)


def init_inbox(inbox_path: Path = DEFAULT_INBOX_PATH) -> Path:
    """Create a starter affiliate_inbox.csv if it does not already exist."""
    if inbox_path.exists():
        return inbox_path
    inbox_path.parent.mkdir(parents=True, exist_ok=True)
    examples = [
        {
            "status": "example",
            "job_id": "",
            "locale": "ko-KR",
            "program": "coupang",
            "product_name": "여기에 쿠팡 상품명 입력 (status를 pending으로 변경)",
            "short_name": "짧은 상품명",
            "price_text": "29,900원",
            "hook_badge": "자취 필수 꿀템",
            "affiliate_url": "https://link.coupang.com/a/example",
            "hub_slug": "my-coupang-item",
            "highlights": "핵심 장점1 | 핵심 장점2 | 핵심 장점3",
            "lyrics": "",
            "style_prompt": "",
            "title": "",
            "caption": "",
            "hashtags": "쿠팡추천템|자취꿀템|살림템",
        },
        {
            "status": "example",
            "job_id": "",
            "locale": "en-US",
            "program": "amazon",
            "product_name": "Replace with Amazon product name (change status to pending)",
            "short_name": "Short Product Name",
            "price_text": "$39.99",
            "hook_badge": "VIRAL AMAZON FIND",
            "affiliate_url": "https://amzn.to/example",
            "hub_slug": "my-amazon-find",
            "highlights": "Benefit 1 | Benefit 2 | Benefit 3",
            "lyrics": "",
            "style_prompt": "",
            "title": "",
            "caption": "",
            "hashtags": "amazonfinds|tiktokmademebuyit|techfinds",
        },
    ]
    _write_rows(inbox_path, examples)
    return inbox_path


def _read_rows(inbox_path: Path) -> list[dict[str, str]]:
    if not inbox_path.exists():
        return []
    with inbox_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        rows: list[dict[str, str]] = []
        for raw in reader:
            row = {col: (raw.get(col) or "").strip() for col in INBOX_COLUMNS}
            if any(row.values()):
                rows.append(row)
        return rows


def _write_rows(inbox_path: Path, rows: list[dict[str, str]]) -> None:
    inbox_path.parent.mkdir(parents=True, exist_ok=True)
    with inbox_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(INBOX_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in INBOX_COLUMNS})


def _split_pipe(raw: str) -> list[str]:
    return [part.strip() for part in raw.split("|") if part.strip()]


def _default_lyrics(locale: str, short_name: str, highlights: list[str]) -> list[dict[str, Any]]:
    if locale == "ko-KR":
        h1 = highlights[0][:20] if highlights else "매일 쓰면 삶의 질 떡상"
        h2 = highlights[1][:20] if len(highlights) > 1 else "가성비까지 완벽한 추천템"
        lines = [
            f"요즘 난리 난 {short_name[:12]}",
            h1,
            h2,
            "프로필 링크에서 지금 확인해!",
        ]
        spans = [(1.0, 5.0), (5.3, 9.5), (9.8, 14.2), (14.6, 19.0)]
    else:
        short = short_name[:22]
        lines = [
            f"Upgrade your day with {short}",
            "Smart clean design built to last",
            "Everyone keeps asking where it is from",
            "Tap the link in bio now",
        ]
        spans = [(0.8, 4.4), (4.6, 8.4), (8.8, 12.6), (13.0, 17.0)]
    return [{"text": text, "start_sec": s, "end_sec": e} for text, (s, e) in zip(lines, spans, strict=True)]


def _build_plan_dict(row: dict[str, str], job_id: str, slug: str, job_dir: Path) -> dict[str, Any]:
    locale = row["locale"] or "ko-KR"
    if locale not in SUPPORTED_LOCALES:
        raise ValueError(f"Unsupported locale in inbox row: {locale}")
    is_ko = locale == "ko-KR"

    product_name = row["product_name"]
    if not product_name:
        raise ValueError("Inbox row missing product_name")
    affiliate_url = row["affiliate_url"]
    if not affiliate_url:
        raise ValueError(f"Inbox row '{product_name}' missing affiliate_url")

    short_name = row["short_name"] or product_name[:24]
    program = row["program"] or ("coupang" if is_ko else "amazon")
    price_text = row["price_text"] or ("특가 확인" if is_ko else "Check price")
    hook_badge = row["hook_badge"] or ("요즘 핫한 추천템" if is_ko else "VIRAL FIND")
    highlights = _split_pipe(row["highlights"]) or (
        [f"{short_name} 핵심 실용 디자인", "매일 쓰기 편한 가성비 구성"]
        if is_ko
        else [f"{short_name} everyday upgrade", "Clean compact design ready out of the box"]
    )

    custom_lines = _split_pipe(row["lyrics"])
    if len(custom_lines) >= 2:
        dur = 20.0 if is_ko else 18.0
        step = (dur - 2.0) / len(custom_lines)
        lyrics = [
            {"text": text, "start_sec": round(0.8 + i * step, 2), "end_sec": round(0.8 + (i + 1) * step - 0.25, 2)}
            for i, text in enumerate(custom_lines)
        ]
    else:
        lyrics = _default_lyrics(locale, short_name, highlights)

    style_prompt = row["style_prompt"] or (
        "bright trendy K-pop city pop, clear sweet Korean female lead vocal, crisp articulation, upbeat short-form commercial jingle"
        if is_ko
        else "upbeat hyper-catchy electro-pop, punchy beat, crisp female vocals, TikTok hook"
    )
    hashtags = _split_pipe(row["hashtags"]) or (
        ["쿠팡추천템", "꿀템", "쇼츠추천"] if is_ko else ["amazonfinds", "tiktokmademebuyit", "musthaves"]
    )
    bg_name = "bg.jpg" if (job_dir / "bg.jpg").exists() else ""

    return {
        "job_id": job_id,
        "locale": locale,
        "product": {
            "name": product_name,
            "short_name": short_name,
            "affiliate_url": affiliate_url,
            "program": program,
            "price_text": price_text,
            "hook_badge": hook_badge,
            "hub_slug": slug,
            "highlights": highlights,
        },
        "audio": {
            "bpm": 122 if is_ko else 126,
            "duration_sec": 20.0 if is_ko else 18.0,
            "style_prompt": style_prompt,
            "key_root_hz": 261.63 if is_ko else 293.66,
        },
        "visual": {
            "accent_hex": "#34D399" if is_ko else "#38BDF8",
            "secondary_hex": "#FBBF24" if is_ko else "#F59E0B",
            "background_image": bg_name,
            "cta_text": "프로필 링크에서 바로 확인" if is_ko else "Tap the link in bio",
        },
        "publish": {
            "title": (row["title"] or (f"{hook_badge} {short_name}" if is_ko else f"{short_name} — {hook_badge}"))[:100],
            "caption": row["caption"] or " · ".join(highlights[:2]),
            "hashtags": hashtags,
        },
        "lyrics": lyrics,
    }


def stage_inbox_jobs(
    inbox_path: Path = DEFAULT_INBOX_PATH,
    jobs_dir: Path = Path("jobs"),
    limit: int = 2,
    locale_filter: str | None = None,
) -> StageResult:
    """Convert up to `limit` pending inbox rows into validated jobs/<id>/plan.json files."""
    if not inbox_path.exists():
        return StageResult(staged_jobs=[], skipped_duplicates=[], remaining_pending=0)

    rows = _read_rows(inbox_path)
    catalog = load_existing_catalog(jobs_dir)
    staged: list[str] = []
    skipped_dups: list[str] = []
    changed = False

    for row in rows:
        if row["status"].lower() != "pending":
            continue
        if locale_filter and row["locale"] != locale_filter:
            continue
        if limit > 0 and len(staged) >= limit:
            continue

        slug = slugify(row["hub_slug"] or row["short_name"] or row["product_name"], fallback="item")
        norm_url = _normalize_url(row["affiliate_url"])
        norm_name = _normalize_name(row["product_name"])

        if slug in catalog.hub_slugs or norm_url in catalog.affiliate_urls or norm_name in catalog.product_names:
            row["status"] = "skipped_duplicate"
            skipped_dups.append(slug)
            changed = True
            continue

        lang_prefix = "ko" if (row["locale"] or "ko-KR") == "ko-KR" else "en"
        job_id = row["job_id"] or f"q_{lang_prefix}_{slug.replace('-', '_')}"
        suffix = 2
        while job_id in catalog.job_ids or (jobs_dir / job_id / "plan.json").exists():
            job_id = f"q_{lang_prefix}_{slug.replace('-', '_')}_{suffix}"
            suffix += 1

        job_dir = jobs_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        plan_dict = _build_plan_dict(row, job_id=job_id, slug=slug, job_dir=job_dir)
        plan_path = job_dir / "plan.json"
        plan_path.write_text(json.dumps(plan_dict, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        load_job_plan(plan_path)  # Strict SSOT validation

        row["status"] = "staged"
        row["job_id"] = job_id
        row["hub_slug"] = slug
        catalog.job_ids.add(job_id)
        catalog.hub_slugs.add(slug)
        catalog.affiliate_urls.add(norm_url)
        catalog.product_names.add(norm_name)
        staged.append(job_id)
        changed = True

    if changed:
        _write_rows(inbox_path, rows)

    remaining = sum(1 for r in rows if r["status"].lower() == "pending")
    return StageResult(staged_jobs=staged, skipped_duplicates=skipped_dups, remaining_pending=remaining)


def sync_inbox_statuses(
    inbox_path: Path = DEFAULT_INBOX_PATH,
    outputs_dir: Path = Path("outputs"),
) -> list[str]:
    """Mark staged inbox rows as `done` once their MP4 and publish_pack.json exist."""
    if not inbox_path.exists():
        return []
    rows = _read_rows(inbox_path)
    marked: list[str] = []
    for row in rows:
        if row["status"].lower() != "staged":
            continue
        job_id = row["job_id"]
        if not job_id:
            continue
        job_out = outputs_dir / job_id
        if (job_out / f"{job_id}.mp4").exists() and (job_out / "publish_pack.json").exists():
            row["status"] = "done"
            marked.append(job_id)
    if marked:
        _write_rows(inbox_path, rows)
    return marked


def summarize_inbox(
    inbox_path: Path = DEFAULT_INBOX_PATH,
    jobs_dir: Path = Path("jobs"),
    outputs_dir: Path = Path("outputs"),
) -> dict[str, Any]:
    rows = _read_rows(inbox_path) if inbox_path.exists() else []
    counts: dict[str, int] = {}
    for row in rows:
        st = row["status"].lower() or "unknown"
        counts[st] = counts.get(st, 0) + 1

    all_jobs = sorted(p.parent.name for p in jobs_dir.glob("*/plan.json")) if jobs_dir.exists() else []
    unproduced = [
        jid
        for jid in all_jobs
        if not ((outputs_dir / jid / f"{jid}.mp4").exists() and (outputs_dir / jid / "publish_pack.json").exists())
    ]
    return {
        "inbox_path": str(inbox_path),
        "inbox_exists": inbox_path.exists(),
        "inbox_counts": counts,
        "total_jobs": len(all_jobs),
        "unproduced_jobs": unproduced,
    }
