"""Static bio link hub builder for Cloudflare Pages & GitHub Pages free hosting."""

from __future__ import annotations

import html
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nyang_auto.batch import discover_plan_files
from nyang_auto.schema import JobPlan


@dataclass(frozen=True)
class HubBuildResult:
    site_dir: Path
    index_path: Path
    redirects_path: Path
    manifest_path: Path
    item_count: int


_HUB_CSS = """\
:root {
  --bg-light: #f6f7fb;
  --bg-dark: #0c0e16;
  --surface-light: #ffffff;
  --surface-dark: #151926;
  --border-light: #dde2ee;
  --border-dark: #262c42;
  --text-light: #121521;
  --text-dark: #f2f4fb;
  --muted-light: #56607a;
  --muted-dark: #9aa5c4;
  --accent-light: #3b49df;
  --accent-dark: #ffe600;
  --accent-ink-light: #ffffff;
  --accent-ink-dark: #11131d;
  --badge-bg-light: #e8ecff;
  --badge-bg-dark: #1f2740;
  --badge-ink-light: #2b38b8;
  --badge-ink-dark: #00f5d4;

  --bg: var(--bg-light);
  --surface: var(--surface-light);
  --border: var(--border-light);
  --text: var(--text-light);
  --muted: var(--muted-light);
  --accent: var(--accent-light);
  --accent-ink: var(--accent-ink-light);
  --badge-bg: var(--badge-bg-light);
  --badge-ink: var(--badge-ink-light);

  @media (prefers-color-scheme: dark) {
    --bg: var(--bg-dark);
    --surface: var(--surface-dark);
    --border: var(--border-dark);
    --text: var(--text-dark);
    --muted: var(--muted-dark);
    --accent: var(--accent-dark);
    --accent-ink: var(--accent-ink-dark);
    --badge-bg: var(--badge-bg-dark);
    --badge-ink: var(--badge-ink-dark);
  }

  @supports (color: light-dark(white, black)) {
    --bg: light-dark(var(--bg-light), var(--bg-dark));
    --surface: light-dark(var(--surface-light), var(--surface-dark));
    --border: light-dark(var(--border-light), var(--border-dark));
    --text: light-dark(var(--text-light), var(--text-dark));
    --muted: light-dark(var(--muted-light), var(--muted-dark));
    --accent: light-dark(var(--accent-light), var(--accent-dark));
    --accent-ink: light-dark(var(--accent-ink-light), var(--accent-ink-dark));
    --badge-bg: light-dark(var(--badge-bg-light), var(--badge-bg-dark));
    --badge-ink: light-dark(var(--badge-ink-light), var(--badge-ink-dark));
  }

  color-scheme: light dark;
}

* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: system-ui, -apple-system, "Segoe UI", "Noto Sans KR", sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.5;
}
.wrap {
  max-width: 860px;
  margin: 0 auto;
  padding: 28px 18px 56px;
}
.hero {
  text-align: center;
  margin-bottom: 24px;
}
.hero h1 {
  margin: 0 0 6px;
  font-size: clamp(1.5rem, 3.5vw, 2.1rem);
  letter-spacing: -0.02em;
}
.hero p {
  margin: 0;
  color: var(--muted);
  font-size: 0.95rem;
}
.filters {
  display: flex;
  justify-content: center;
  gap: 8px;
  margin: 18px 0 24px;
  flex-wrap: wrap;
}
.filter-btn {
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  padding: 8px 16px;
  border-radius: 999px;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
}
.filter-btn[aria-pressed="true"] {
  background: var(--accent);
  color: var(--accent-ink);
  border-color: transparent;
}
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 360px), 1fr));
  gap: 18px;
}
.card-slot {
  container-type: inline-size;
}
.card {
  display: grid;
  gap: 12px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 18px;
  padding: 16px;
  position: relative;
  transition: transform 160ms ease, border-color 160ms ease;
}
.card:has(a.card-link:hover) {
  transform: translateY(-2px);
  border-color: var(--accent);
}
.card:has(a.card-link:focus-visible) {
  outline: 2px solid var(--accent);
  outline-offset: 3px;
}
.card > img {
  width: 100%;
  aspect-ratio: 16 / 10;
  object-fit: cover;
  border-radius: 12px;
  display: block;
}
.card header {
  display: grid;
  gap: 6px;
}
.meta-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.badge {
  background: var(--badge-bg);
  color: var(--badge-ink);
  font-size: 0.75rem;
  font-weight: 700;
  padding: 4px 10px;
  border-radius: 999px;
}
.price {
  font-weight: 700;
  font-size: 0.95rem;
}
.card h2 {
  margin: 0;
  font-size: 1.15rem;
  line-height: 1.3;
}
.card a.card-link {
  color: inherit;
  text-decoration: none;
}
.card a.card-link:focus-visible { outline: none; }
.card a.card-link::after {
  content: "";
  position: absolute;
  inset: 0;
}
.card p {
  margin: 0;
  color: var(--muted);
  font-size: 0.92rem;
}
.card footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 4px;
}
.cta-pill {
  background: var(--accent);
  color: var(--accent-ink);
  font-weight: 700;
  font-size: 0.88rem;
  padding: 8px 14px;
  border-radius: 10px;
}
.disclosure {
  font-size: 0.75rem;
  color: var(--muted);
  margin-top: 2px;
}
@container (min-width: 520px) {
  .card:has(> img) {
    grid-template-columns: 180px 1fr;
    align-items: start;
  }
  .card:has(> img) > img {
    grid-row: 1 / span 3;
    aspect-ratio: 3 / 4;
    height: 100%;
  }
}
.site-footer {
  margin-top: 36px;
  text-align: center;
  font-size: 0.8rem;
  color: var(--muted);
}
.hidden { display: none; }
"""


def _render_card_html(plan: JobPlan, thumb_rel: str | None) -> str:
    slug = html.escape(plan.product.hub_slug)
    badge = html.escape(plan.resolved_badge())
    title = html.escape(plan.product.name)
    price = html.escape(plan.product.price_text)
    caption = html.escape(plan.publish.caption)
    cta = html.escape(plan.resolved_cta())
    disclosure = html.escape(plan.resolved_disclosure())
    locale = html.escape(plan.locale)

    img_tag = (
        f'<img src="{html.escape(thumb_rel)}" alt="{title}" loading="lazy">'
        if thumb_rel
        else ""
    )
    price_tag = f'<span class="price">{price}</span>' if price else ""

    return f"""    <div class="card-slot" data-locale="{locale}">
      <article class="card">
        {img_tag}
        <header>
          <div class="meta-row">
            <span class="badge">{badge}</span>
            {price_tag}
          </div>
          <h2><a class="card-link" href="./p/{slug}/">{title}</a></h2>
        </header>
        <div>
          <p>{caption}</p>
          <p class="disclosure">{disclosure}</p>
        </div>
        <footer>
          <span class="cta-pill">{cta}</span>
        </footer>
      </article>
    </div>"""


def _render_redirect_html(plan: JobPlan) -> str:
    title = html.escape(plan.product.name)
    url = html.escape(plan.product.affiliate_url, quote=True)
    disclosure = html.escape(plan.resolved_disclosure())
    js_url = json.dumps(plan.product.affiliate_url)
    return f"""<!doctype html>
<html lang="{html.escape(plan.locale)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light dark">
  <meta http-equiv="refresh" content="0;url={url}">
  <meta name="robots" content="noindex">
  <title>{title}</title>
  <style>
    :root {{ color-scheme: light dark; font-family: system-ui, sans-serif; }}
    body {{ display: grid; place-items: center; min-height: 100svh; margin: 0; padding: 24px; text-align: center; }}
    main {{ max-width: 460px; }}
    a.btn {{ display: inline-block; margin-top: 14px; padding: 12px 22px; border-radius: 10px; font-weight: 700; text-decoration: none; background: #3b49df; color: #fff; }}
    p.note {{ font-size: 0.8rem; opacity: 0.72; margin-top: 18px; }}
  </style>
  <script>window.location.replace({js_url});</script>
</head>
<body>
  <main>
    <h1>{title}</h1>
    <p>Redirecting to the featured product...</p>
    <a class="btn" href="{url}" rel="sponsored noopener noreferrer">Open Product Link</a>
    <p class="note">{disclosure}</p>
  </main>
</body>
</html>
"""


def build_bio_hub(
    source: Path,
    site_dir: Path,
    hub_title: str = "Featured Finds Hub",
    hub_subtitle: str = "Products featured in our short-form music videos",
) -> HubBuildResult:
    """Build a static bio link hub (index.html, /p/<slug>/, _redirects, manifest)."""
    jobs = discover_plan_files(source)
    site_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = site_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    cards_html: list[str] = []
    redirect_lines: list[str] = []
    manifest_items: list[dict[str, Any]] = []

    for plan_path, plan in jobs:
        slug = plan.product.hub_slug
        thumb_rel: str | None = None
        if plan.visual.background_image:
            bg_src = Path(plan.visual.background_image)
            if not bg_src.is_absolute():
                bg_src = plan_path.parent / bg_src
            if bg_src.exists():
                ext = bg_src.suffix or ".jpg"
                dest = assets_dir / f"{slug}{ext}"
                shutil.copy2(bg_src, dest)
                thumb_rel = f"./assets/{slug}{ext}"

        cards_html.append(_render_card_html(plan, thumb_rel))

        # Per-slug static redirect page (works on GitHub Pages + Cloudflare Pages)
        slug_dir = site_dir / "p" / slug
        slug_dir.mkdir(parents=True, exist_ok=True)
        (slug_dir / "index.html").write_text(_render_redirect_html(plan), encoding="utf-8")

        # Edge redirect rule (Cloudflare Pages / Netlify)
        redirect_lines.append(f"/p/{slug} {plan.product.affiliate_url} 302")
        redirect_lines.append(f"/p/{slug}/ {plan.product.affiliate_url} 302")

        manifest_items.append(
            {
                "job_id": plan.job_id,
                "slug": slug,
                "locale": plan.locale,
                "program": plan.product.program,
                "name": plan.product.name,
                "price_text": plan.product.price_text,
                "hub_path": f"/p/{slug}/",
                "affiliate_url": plan.product.affiliate_url,
                "disclosure": plan.resolved_disclosure(),
            }
        )

    index_html = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light dark">
  <title>{html.escape(hub_title)}</title>
  <style>
{_HUB_CSS}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="hero">
      <h1>{html.escape(hub_title)}</h1>
      <p>{html.escape(hub_subtitle)}</p>
      <nav class="filters" aria-label="Language filter">
        <button class="filter-btn" type="button" data-filter="all" aria-pressed="true">All</button>
        <button class="filter-btn" type="button" data-filter="en-US" aria-pressed="false">Global (EN)</button>
        <button class="filter-btn" type="button" data-filter="ko-KR" aria-pressed="false">한국 (KO)</button>
      </nav>
    </header>
    <main class="grid">
{chr(10).join(cards_html)}
    </main>
    <footer class="site-footer">
      <p>Links on this page may include affiliate commissions at no extra cost to you. / 일부 링크는 제휴 수수료가 포함될 수 있습니다.</p>
    </footer>
  </div>
  <script>
    const buttons = document.querySelectorAll('.filter-btn');
    const slots = document.querySelectorAll('.card-slot');
    for (const btn of buttons) {{
      btn.addEventListener('click', () => {{
        const target = btn.dataset.filter;
        for (const b of buttons) b.setAttribute('aria-pressed', String(b === btn));
        for (const slot of slots) {{
          slot.classList.toggle('hidden', target !== 'all' && slot.dataset.locale !== target);
        }}
      }});
    }}
  </script>
</body>
</html>
"""

    index_path = site_dir / "index.html"
    index_path.write_text(index_html, encoding="utf-8")

    redirects_path = site_dir / "_redirects"
    redirects_path.write_text("\n".join(redirect_lines) + ("\n" if redirect_lines else ""), encoding="utf-8")

    manifest_path = site_dir / "hub_manifest.json"
    manifest_path.write_text(
        json.dumps({"items": manifest_items}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    return HubBuildResult(
        site_dir=site_dir,
        index_path=index_path,
        redirects_path=redirects_path,
        manifest_path=manifest_path,
        item_count=len(manifest_items),
    )
