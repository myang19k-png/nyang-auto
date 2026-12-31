"""Dynamic 9:16 ASS subtitle generator with karaoke word highlight & safe-zone overlays."""

from __future__ import annotations

import re
from pathlib import Path

from nyang_auto.schema import JobPlan, LyricLine


def hex_to_ass_color(hex_color: str, alpha: int = 0) -> str:
    """Convert #RRGGBB + alpha (0=opaque, 255=transparent) to ASS &HAABBGGRR."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6 or not re.fullmatch(r"[0-9A-Fa-f]{6}", cleaned):
        raise ValueError(f"Invalid hex color: {hex_color}")
    rr, gg, bb = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    aa = max(0, min(255, alpha))
    return f"&H{aa:02X}{bb.upper()}{gg.upper()}{rr.upper()}"


def format_ass_time(seconds: float) -> str:
    """Format seconds to ASS timestamp H:MM:SS.cs (centiseconds)."""
    clamped = max(0.0, seconds)
    total_cs = round(clamped * 100)
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def escape_ass_text(text: str) -> str:
    """Escape ASS override braces and linebreaks safely."""
    return (
        text.replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\r\n", r"\N")
        .replace("\n", r"\N")
    )


def _wrap_lyric_display(text: str, max_chars: int = 18) -> str:
    """Soft-wrap long lines into at most two punchy balanced lines."""
    stripped = text.strip()
    if len(stripped) <= max_chars or "\n" in stripped:
        return stripped
    tokens = stripped.split(" ")
    if len(tokens) <= 1:
        return stripped
    mid = len(stripped) // 2
    best_idx = 1
    best_dist = len(stripped)
    acc = 0
    for idx in range(1, len(tokens)):
        acc += len(tokens[idx - 1]) + (1 if idx > 1 else 0)
        dist = abs(acc - mid)
        if dist < best_dist:
            best_dist = dist
            best_idx = idx
    return " ".join(tokens[:best_idx]) + "\n" + " ".join(tokens[best_idx:])


def build_karaoke_text(line: LyricLine) -> str:
    """Build ASS {\\kf..} karaoke string using WordTiming if present, else weighted tokens."""
    if line.words:
        chunks: list[str] = []
        cursor = line.start_sec
        for idx, word in enumerate(line.words):
            gap_cs = max(0, round((word.start_sec - cursor) * 100))
            if gap_cs > 0:
                chunks.append(f"{{\\k{gap_cs}}}")
            dur_cs = max(5, round((word.end_sec - word.start_sec) * 100))
            sep = " " if idx < len(line.words) - 1 else ""
            chunks.append(f"{{\\kf{dur_cs}}}{escape_ass_text(word.text)}{sep}")
            cursor = word.end_sec
        return "".join(chunks)

    wrapped = _wrap_lyric_display(line.text)
    total_cs = max(20, round((line.end_sec - line.start_sec) * 100))
    # Split preserving spaces and newlines so karaoke sweeps word-by-word
    parts = re.split(r"(\s+)", wrapped)
    non_empty = [p for p in parts if p and not p.isspace()]
    total_weight = sum(max(1, len(p)) for p in non_empty) or 1

    allocated = 0
    non_space_seen = 0
    chunks = []
    for part in parts:
        if not part:
            continue
        if "\n" in part:
            chunks.append(r"\N")
            continue
        if part.isspace():
            chunks.append(" ")
            continue
        non_space_seen += 1
        if non_space_seen == len(non_empty):
            cs = max(5, total_cs - allocated)
        else:
            cs = max(5, round(total_cs * (len(part) / total_weight)))
            allocated += cs
        chunks.append(f"{{\\kf{cs}}}{escape_ass_text(part)}")
    return "".join(chunks)


def generate_ass_content(plan: JobPlan) -> str:
    """Build complete 9:16 ASS script with karaoke lyrics, preview, badge, CTA, and disclosure."""
    w, h = plan.visual.width, plan.visual.height
    font = plan.visual.font_name
    accent = hex_to_ass_color(plan.visual.accent_hex, alpha=0)
    secondary = hex_to_ass_color(plan.visual.secondary_hex, alpha=0)
    white = "&H00FFFFFF"
    soft_white = "&H55FFFFFF"
    muted = "&H45E8E8F0"
    dark_outline = "&H00101018"
    shadow = "&H90000000"
    box_bg = "&H66121222"

    # PrimaryColour = filled karaoke highlight (accent), SecondaryColour = pre-fill (white)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Badge,{font},40,{secondary},{secondary},{box_bg},{box_bg},-1,0,0,0,100,100,2,0,3,18,0,8,70,70,150,1
Style: ProductTitle,{font},44,{white},{white},{dark_outline},{shadow},-1,0,0,0,100,100,0,0,1,4,3,8,70,70,245,1
Style: LyricMain,{font},78,{accent},{white},{dark_outline},{shadow},-1,0,0,0,100,100,1,0,1,6,4,5,80,80,0,1
Style: LyricNext,{font},46,{soft_white},{soft_white},{dark_outline},{shadow},0,0,0,0,100,100,0,0,1,3,2,5,90,90,0,1
Style: CTA,{font},44,{accent},{accent},{box_bg},{box_bg},-1,0,0,0,100,100,1,0,3,16,0,2,70,70,415,1
Style: Disclosure,{font},24,{muted},{muted},{dark_outline},{shadow},0,0,0,0,100,100,0,0,1,2,1,2,70,70,340,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    end_ts = format_ass_time(plan.audio.duration_sec)
    events: list[str] = []

    # Persistent safe-zone overlays (top badge, product title, CTA, mandatory disclosure)
    badge_text = escape_ass_text(f"★  {plan.resolved_badge()}  ★")
    events.append(f"Dialogue: 1,0:00:00.00,{end_ts},Badge,,0,0,0,,{{\\fad(250,250)}}{badge_text}")

    product_line = plan.product.short_name
    if plan.product.price_text:
        product_line = f"{product_line}  ·  {plan.product.price_text}"
    events.append(
        f"Dialogue: 1,0:00:00.00,{end_ts},ProductTitle,,0,0,0,,{{\\fad(250,250)}}{escape_ass_text(product_line)}"
    )

    cta_text = escape_ass_text(f"▼  {plan.resolved_cta()}  ▼")
    events.append(f"Dialogue: 1,0:00:00.00,{end_ts},CTA,,0,0,0,,{{\\fad(300,300)}}{cta_text}")

    disclosure_text = escape_ass_text(plan.resolved_disclosure())
    events.append(f"Dialogue: 1,0:00:00.00,{end_ts},Disclosure,,0,0,0,,{disclosure_text}")

    # Karaoke lyric lines + upcoming line preview
    cx = w // 2
    main_y = int(h * 0.46)
    next_y = int(h * 0.57)
    pop_tag = r"\fscx86\fscy86\t(0,110,\fscx103\fscy103)\t(110,180,\fscx100\fscy100)"

    for idx, line in enumerate(plan.lyrics):
        start_ts = format_ass_time(line.start_sec)
        line_end_ts = format_ass_time(line.end_sec)
        karaoke = build_karaoke_text(line)
        events.append(
            f"Dialogue: 2,{start_ts},{line_end_ts},LyricMain,,0,0,0,,"
            f"{{\\an5\\pos({cx},{main_y}){pop_tag}\\fad(80,100)}}{karaoke}"
        )

        # Preview the next line subtly underneath so viewers anticipate the hook
        if idx + 1 < len(plan.lyrics):
            nxt = plan.lyrics[idx + 1]
            nxt_text = escape_ass_text(nxt.text)
            events.append(
                f"Dialogue: 1,{start_ts},{line_end_ts},LyricNext,,0,0,0,,"
                f"{{\\an5\\pos({cx},{next_y})\\fad(120,120)}}{nxt_text}"
            )

    return header + "\n".join(events) + "\n"


def write_ass_file(plan: JobPlan, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(generate_ass_content(plan), encoding="utf-8")
    return output_path
