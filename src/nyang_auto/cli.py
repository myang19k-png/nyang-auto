"""Command-line interface for nyang-auto."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from nyang_auto.align_lyrics import align_plan_lyrics, detect_alignment_warnings
from nyang_auto.batch import run_batch
from nyang_auto.cli_inbox import register_inbox_subcommands
from nyang_auto.cli_youtube import register_youtube_subcommands
from nyang_auto.hub_builder import build_bio_hub
from nyang_auto.music_acestep import generate_acestep_track
from nyang_auto.renderer import probe_video, render_job
from nyang_auto.schema import load_job_plan


def _cmd_validate(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    plan = load_job_plan(plan_path)
    summary = {
        "valid": True,
        "job_id": plan.job_id,
        "locale": plan.locale,
        "program": plan.product.program,
        "duration_sec": plan.audio.duration_sec,
        "lyric_lines": len(plan.lyrics),
        "disclosure": plan.resolved_disclosure(),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _cmd_generate_music(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    plan = load_job_plan(plan_path)
    out_audio = (
        Path(args.output)
        if args.output
        else Path(args.output_dir) / plan.job_id / "track_acestep.wav"
    )
    result = generate_acestep_track(
        plan=plan,
        output_path=out_audio,
        seed=args.seed,
        steps=args.steps,
        thinking=args.thinking,
        lm_model=args.lm_model,
    )
    print(
        json.dumps(
            {
                "job_id": plan.job_id,
                "audio_path": str(result.audio_path),
                "language": result.language,
                "bpm": result.bpm,
                "duration_sec": result.duration_sec,
                "thinking": result.thinking,
                "seed": result.seed,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _cmd_align(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    plan = load_job_plan(plan_path)
    raw_data = json.loads(plan_path.read_text(encoding="utf-8"))
    out_plan = (
        Path(args.output)
        if args.output
        else Path(args.output_dir) / plan.job_id / "plan_synced.json"
    )
    synced = align_plan_lyrics(
        plan=plan,
        raw_plan_data=raw_data,
        audio_path=Path(args.audio),
        synced_plan_out=out_plan,
        whisper_model=args.whisper_model,
        device=args.device,
    )
    print(json.dumps({"job_id": plan.job_id, "synced_plan": str(synced)}, ensure_ascii=False, indent=2))
    return 0


def _cmd_render(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    plan = load_job_plan(plan_path)
    plan_dir = Path(args.asset_dir) if args.asset_dir else plan_path.parent
    artifacts = render_job(
        plan,
        output_dir=Path(args.output_dir),
        plan_dir=plan_dir,
        hub_base_url=args.hub_base_url,
    )
    info = probe_video(artifacts.video_path)
    out = {
        "job_id": plan.job_id,
        "locale": plan.locale,
        "video": str(artifacts.video_path),
        "audio": str(artifacts.audio_path),
        "ass": str(artifacts.ass_path),
        "publish_pack": str(artifacts.publish_pack_path),
        "probe": info,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def _cmd_produce(args: argparse.Namespace) -> int:
    """Full End-to-End local GPU pipeline: ACE-Step 1.5 -> stable-ts align -> ffmpeg render."""
    plan_path = Path(args.plan)
    plan = load_job_plan(plan_path)
    raw_data = json.loads(plan_path.read_text(encoding="utf-8"))
    job_out = Path(args.output_dir) / plan.job_id

    audio_path = job_out / "track_acestep.wav"
    music = generate_acestep_track(
        plan=plan,
        output_path=audio_path,
        seed=args.seed,
        steps=args.steps,
        thinking=args.thinking,
        lm_model=args.lm_model,
    )

    synced_plan_path = job_out / "plan_synced.json"
    if not args.skip_align:
        align_plan_lyrics(
            plan=plan,
            raw_plan_data=raw_data,
            audio_path=music.audio_path,
            synced_plan_out=synced_plan_path,
            whisper_model=args.whisper_model,
            device=args.align_device,
        )
        render_plan = load_job_plan(synced_plan_path)
    else:
        raw_data.setdefault("audio", {})["audio_path"] = str(music.audio_path.resolve())
        synced_plan_path.write_text(json.dumps(raw_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        render_plan = load_job_plan(synced_plan_path)

    artifacts = render_job(
        render_plan,
        output_dir=Path(args.output_dir),
        plan_dir=plan_path.parent,
        hub_base_url=args.hub_base_url,
    )
    synced_raw = json.loads(synced_plan_path.read_text(encoding="utf-8"))
    alignment_warnings = detect_alignment_warnings(
        synced_raw.get("lyrics", []),
        total_duration_sec=render_plan.audio.duration_sec,
    )
    info = probe_video(artifacts.video_path)
    print(
        json.dumps(
            {
                "job_id": plan.job_id,
                "locale": plan.locale,
                "seed": music.seed,
                "thinking": music.thinking,
                "audio": str(artifacts.audio_path),
                "synced_plan": str(synced_plan_path),
                "alignment_warnings": alignment_warnings,
                "video": str(artifacts.video_path),
                "publish_pack": str(artifacts.publish_pack_path),
                "probe": info,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    summary = run_batch(
        source=Path(args.source),
        output_dir=Path(args.output_dir),
        mode=args.mode,
        locale_filter=args.locale or None,
        limit=args.limit,
        skip_existing=args.skip_existing,
        base_seed=args.seed,
        max_retries=args.max_retries,
        steps=args.steps,
        thinking=args.thinking,
        lm_model=args.lm_model,
        whisper_model=args.whisper_model,
        align_device=args.align_device,
        hub_base_url=args.hub_base_url,
    )
    print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
    return 0 if summary.failed == 0 else 1


def _cmd_build_hub(args: argparse.Namespace) -> int:
    res = build_bio_hub(
        source=Path(args.source),
        site_dir=Path(args.site_dir),
        hub_title=args.title,
        hub_subtitle=args.subtitle,
    )
    print(
        json.dumps(
            {
                "site_dir": str(res.site_dir),
                "index": str(res.index_path),
                "redirects": str(res.redirects_path),
                "manifest": str(res.manifest_path),
                "items": res.item_count,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nyang-auto",
        description="Local open-source 9:16 affiliate lyric video pipeline",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate a plan.json file")
    p_val.add_argument("plan", help="Path to job plan.json")
    p_val.set_defaults(func=_cmd_validate)

    p_mus = sub.add_parser("generate-music", help="Generate vocal track via local ACE-Step 1.5")
    p_mus.add_argument("plan", help="Path to job plan.json")
    p_mus.add_argument("-o", "--output", default="", help="Optional WAV output path")
    p_mus.add_argument("--output-dir", default="outputs")
    p_mus.add_argument("--seed", type=int, default=-1)
    p_mus.add_argument("--steps", type=int, default=8)
    p_mus.add_argument(
        "--thinking",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Enable/disable 5Hz LM planner (default: auto-on for ko-KR)",
    )
    p_mus.add_argument("--lm-model", default="acestep-5Hz-lm-0.6B")
    p_mus.set_defaults(func=_cmd_generate_music)

    p_aln = sub.add_parser("align", help="Force-align lyrics to vocal audio via stable-ts")
    p_aln.add_argument("plan", help="Path to job plan.json")
    p_aln.add_argument("--audio", required=True, help="Path to generated vocal WAV")
    p_aln.add_argument("-o", "--output", default="", help="Optional synced plan JSON path")
    p_aln.add_argument("--output-dir", default="outputs")
    p_aln.add_argument("--whisper-model", default="base")
    p_aln.add_argument("--device", default="cpu")
    p_aln.set_defaults(func=_cmd_align)

    p_ren = sub.add_parser("render", help="Render a 9:16 lyric video and publish pack")
    p_ren.add_argument("plan", help="Path to job plan.json")
    p_ren.add_argument("-o", "--output-dir", default="outputs")
    p_ren.add_argument("--asset-dir", default="", help="Optional base directory for relative assets")
    p_ren.add_argument("--hub-base-url", default="")
    p_ren.set_defaults(func=_cmd_render)

    p_prod = sub.add_parser("produce", help="End-to-end: ACE-Step -> stable-ts align -> ffmpeg render")
    p_prod.add_argument("plan", help="Path to job plan.json")
    p_prod.add_argument("-o", "--output-dir", default="outputs")
    p_prod.add_argument("--seed", type=int, default=-1)
    p_prod.add_argument("--steps", type=int, default=8)
    p_prod.add_argument(
        "--thinking",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Enable/disable 5Hz LM planner (default: auto-on for ko-KR)",
    )
    p_prod.add_argument("--lm-model", default="acestep-5Hz-lm-0.6B")
    p_prod.add_argument("--skip-align", action="store_true")
    p_prod.add_argument("--whisper-model", default="base")
    p_prod.add_argument("--align-device", default="cpu")
    p_prod.add_argument("--hub-base-url", default="")
    p_prod.set_defaults(func=_cmd_produce)

    p_bat = sub.add_parser("batch", help="Process a folder or queue manifest of plan.json jobs")
    p_bat.add_argument("source", nargs="?", default="jobs", help="Jobs directory or queue.json")
    p_bat.add_argument("-o", "--output-dir", default="outputs")
    p_bat.add_argument("--mode", choices=["produce", "render"], default="produce")
    p_bat.add_argument("--locale", choices=["en-US", "ko-KR"], default="")
    p_bat.add_argument("--limit", type=int, default=None)
    p_bat.add_argument(
        "--skip-existing",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Skip jobs that already have an output .mp4 and publish_pack.json",
    )
    p_bat.add_argument("--seed", type=int, default=2027)
    p_bat.add_argument("--max-retries", type=int, default=1)
    p_bat.add_argument("--steps", type=int, default=8)
    p_bat.add_argument(
        "--thinking",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Enable/disable 5Hz LM planner (default: auto-on for ko-KR)",
    )
    p_bat.add_argument("--lm-model", default="acestep-5Hz-lm-0.6B")
    p_bat.add_argument("--whisper-model", default="base")
    p_bat.add_argument("--align-device", default="cpu")
    p_bat.add_argument("--hub-base-url", default="")
    p_bat.set_defaults(func=_cmd_batch)

    p_hub = sub.add_parser("build-hub", help="Build static bio link hub (Cloudflare/GitHub Pages)")
    p_hub.add_argument("source", nargs="?", default="jobs", help="Jobs directory or queue.json")
    p_hub.add_argument("-o", "--site-dir", default="site", help="Output static site directory")
    p_hub.add_argument("--title", default="Featured Finds Hub")
    p_hub.add_argument("--subtitle", default="Products featured in our short-form music videos")
    p_hub.set_defaults(func=_cmd_build_hub)

    register_inbox_subcommands(sub)
    register_youtube_subcommands(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
