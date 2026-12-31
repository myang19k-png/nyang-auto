"""FFmpeg 9:16 lyric video composer (background + waveform + karaoke ASS)."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from nyang_auto.audio_demo import generate_demo_beat
from nyang_auto.lyrics_ass import write_ass_file
from nyang_auto.publish_pack import write_publish_pack
from nyang_auto.schema import JobPlan


@dataclass(frozen=True)
class RenderArtifacts:
    video_path: Path
    audio_path: Path
    ass_path: Path
    publish_pack_path: Path


def _hex_to_ffmpeg_color(hex_color: str) -> str:
    return "0x" + hex_color.strip().lstrip("#").upper()


def _escape_filter_path(path: Path) -> str:
    """Escape a file path for ffmpeg filter option values."""
    text = str(path.resolve())
    for ch in ("\\", ":", "'", "[", "]", ",", ";"):
        text = text.replace(ch, f"\\{ch}")
    return text


def _resolve_optional_asset(raw_path: str | None, plan_dir: Path) -> Path | None:
    if not raw_path:
        return None
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = plan_dir / candidate
    if not candidate.exists():
        raise FileNotFoundError(f"Asset not found: {candidate}")
    return candidate


def render_job(
    plan: JobPlan,
    output_dir: Path,
    plan_dir: Path | None = None,
    hub_base_url: str = "",
) -> RenderArtifacts:
    """Render a complete 9:16 lyric short (.mp4) plus ASS and publish_pack.json."""
    base_dir = plan_dir or Path.cwd()
    job_out = output_dir / plan.job_id
    job_out.mkdir(parents=True, exist_ok=True)

    # 1. Resolve or generate audio (Step 2 ACE-Step WAV plugs in via plan.audio.audio_path)
    existing_audio = _resolve_optional_asset(plan.audio.audio_path, base_dir)
    if existing_audio is not None:
        audio_path = existing_audio
    else:
        audio_path = job_out / "track_demo.wav"
        generate_demo_beat(
            output_path=audio_path,
            duration_sec=plan.audio.duration_sec,
            bpm=plan.audio.bpm,
            root_hz=plan.audio.key_root_hz,
        )

    # 2. Generate karaoke ASS script
    ass_path = write_ass_file(plan, job_out / "lyrics.ass")

    # 3. Compose 9:16 video with ffmpeg
    w, h, fps = plan.visual.width, plan.visual.height, plan.visual.fps
    dur = plan.audio.duration_sec
    bg_img = _resolve_optional_asset(plan.visual.background_image, base_dir)
    product_img = _resolve_optional_asset(plan.visual.product_image, base_dir)
    video_path = job_out / f"{plan.job_id}.mp4"

    accent_c = _hex_to_ffmpeg_color(plan.visual.accent_hex)
    secondary_c = _hex_to_ffmpeg_color(plan.visual.secondary_hex)
    wave_w = int(w * 0.72)
    wave_h = int(h * 0.046)
    wave_y = int(h * 0.705)
    total_frames = max(1, round(dur * fps))
    ass_escaped = _escape_filter_path(ass_path)

    cmd: list[str] = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    filter_parts: list[str] = []

    if bg_img is not None:
        # Feed single image into zoompan so smooth Ken Burns zoom advances across all frames
        zoom_w, zoom_h = int(w * 1.2), int(h * 1.2)
        cmd += ["-i", str(bg_img)]
        audio_idx = 1
        filter_parts.append(
            f"[0:v]scale={zoom_w}:{zoom_h}:force_original_aspect_ratio=increase,"
            f"crop={zoom_w}:{zoom_h},"
            f"zoompan=z='1+0.09*on/{total_frames}':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={total_frames}:s={w}x{h}:fps={fps},"
            f"eq=brightness=-0.06:contrast=1.06:saturation=1.08,format=rgba[bg_base]"
        )
        # Compact dark glass scrim behind lyric band only so photo subject stays unobstructed
        scrim_x = int(w * 0.05)
        scrim_w = w - 2 * scrim_x
        scrim_y = int(h * 0.39)
        scrim_h = int(h * 0.22)
        filter_parts.append(
            f"[bg_base]drawbox=x={scrim_x}:y={scrim_y}:w={scrim_w}:h={scrim_h}:"
            f"color=black@0.34:t=fill[bg]"
        )
    else:
        # Fast low-res animated neon-dark gradient upscaled smoothly to 1080x1920
        gw, gh = 180, 320
        cmd += ["-f", "lavfi", "-i", f"color=c=black:s={gw}x{gh}:d={dur:.3f}:r={fps}"]
        audio_idx = 1
        filter_parts.append(
            "[0:v]format=rgb24,"
            "geq="
            "r='clip(16+22*sin(2*PI*T*0.28+Y/110)+14*cos(X/75),0,255)':"
            "g='clip(12+16*sin(2*PI*T*0.20+X/95)+10*cos(Y/120),0,255)':"
            "b='clip(38+36*cos(2*PI*T*0.24-Y/130)+22*sin(X/70),0,255)',"
            f"scale={w}:{h}:flags=bicubic,format=rgba[bg]"
        )

    cmd += ["-i", str(audio_path)]

    next_input_idx = audio_idx + 1
    current_v = "bg"

    if product_img is not None:
        cmd += ["-loop", "1", "-t", f"{dur:.3f}", "-i", str(product_img)]
        card_size = int(w * 0.38)
        card_y = int(h * 0.19)
        filter_parts.append(
            f"[{next_input_idx}:v]scale={card_size}:{card_size}:force_original_aspect_ratio=decrease,"
            f"format=rgba[prod]"
        )
        filter_parts.append(
            f"[{current_v}][prod]overlay=(W-w)/2:{card_y}:shortest=1[v_prod]"
        )
        current_v = "v_prod"

    # Sleek audio-reactive neon waveform with soft glow pass synced to the beat
    filter_parts.append(
        f"[{audio_idx}:a]showwaves=s={wave_w}x{wave_h}:mode=cline:rate={fps}:"
        f"scale=sqrt:draw=full:colors={accent_c}|{secondary_c},format=rgba,"
        f"colorchannelmixer=aa=0.82,split[w_raw][w_glow_src]"
    )
    filter_parts.append("[w_glow_src]gblur=sigma=6,colorchannelmixer=aa=0.55[w_glow]")
    filter_parts.append(
        f"[{current_v}][w_glow]overlay=(W-w)/2:{wave_y}:shortest=1[v_glow]"
    )
    filter_parts.append(
        f"[v_glow][w_raw]overlay=(W-w)/2:{wave_y}:shortest=1,"
        f"ass=filename='{ass_escaped}',format=yuv420p[vout]"
    )

    cmd += [
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[vout]",
        "-map",
        f"{audio_idx}:a",
        "-t",
        f"{dur:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "21",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(video_path),
    ]

    result = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed (exit {result.returncode}): {result.stderr.strip()}")

    pack_path = write_publish_pack(
        plan,
        video_path=video_path,
        output_path=job_out / "publish_pack.json",
        hub_base_url=hub_base_url,
    )
    return RenderArtifacts(
        video_path=video_path,
        audio_path=audio_path,
        ass_path=ass_path,
        publish_pack_path=pack_path,
    )


def probe_video(video_path: Path) -> dict[str, object]:
    """Return compact ffprobe stream/format metadata for verification."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate",
        "-of",
        "json",
        str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(res.stdout)
