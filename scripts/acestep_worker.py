"""Isolated ACE-Step 1.5 worker executed inside tools/ACE-Step-1.5/.venv.

Running ACE-Step in a short-lived subprocess guarantees 100% GPU VRAM (8GB)
and system RAM (11GB) are released back to WSL2 before alignment/rendering.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate vocal audio via ACE-Step 1.5")
    parser.add_argument("--project-root", required=True, help="Path to tools/ACE-Step-1.5")
    parser.add_argument("--caption", required=True, help="Music style prompt")
    parser.add_argument("--lyrics", required=True, help="Lyrics text (supports [Chorus] etc.)")
    parser.add_argument("--language", default="en", help="Vocal language code (en, ko, ...)")
    parser.add_argument("--bpm", type=int, default=124)
    parser.add_argument("--duration", type=float, default=15.0)
    parser.add_argument("--seed", type=int, default=-1)
    parser.add_argument("--steps", type=int, default=8)
    parser.add_argument("--model", default="acestep-v15-turbo")
    parser.add_argument("--lm-model", default="acestep-5Hz-lm-0.6B")
    parser.add_argument("--thinking", action="store_true", help="Enable 5Hz LM CoT reasoning")
    parser.add_argument("--output", required=True, help="Destination WAV file path")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    project_root = Path(args.project_root).resolve()
    sys.path.insert(0, str(project_root))

    from acestep.handler import AceStepHandler
    from acestep.inference import GenerationConfig, GenerationParams, generate_music
    from acestep.llm_inference import LLMHandler

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_path.parent / "_acestep_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    # 8GB VRAM safe defaults (tier3/tier4): offload DiT & encoders to CPU between stages
    dit_handler = AceStepHandler()
    status, ok = dit_handler.initialize_service(
        project_root=str(project_root),
        config_path=args.model,
        device="cuda",
        offload_to_cpu=True,
        offload_dit_to_cpu=True,
    )
    if not ok:
        raise RuntimeError(f"ACE-Step DiT init failed: {status}")

    llm_handler = LLMHandler()
    use_thinking = False
    if args.thinking:
        checkpoints_dir = project_root / "checkpoints"
        lm_status, lm_ok = llm_handler.initialize(
            checkpoint_dir=str(checkpoints_dir),
            lm_model_path=args.lm_model,
            backend="pt",
            device="cuda",
            offload_to_cpu=True,
        )
        if lm_ok:
            use_thinking = True
        else:
            print(f"[acestep_worker] LM init skipped ({lm_status}); using DiT-only", file=sys.stderr)

    params = GenerationParams(
        task_type="text2music",
        caption=args.caption,
        lyrics=args.lyrics,
        vocal_language=args.language,
        bpm=args.bpm,
        duration=args.duration,
        inference_steps=args.steps,
        seed=args.seed,
        thinking=use_thinking,
        lm_temperature=0.75,
        use_cot_metas=False,
        use_cot_caption=False,
        use_cot_language=False,
        enable_normalization=True,
        normalization_db=-1.0,
    )
    config = GenerationConfig(
        batch_size=1,
        use_random_seed=(args.seed < 0),
        seeds=None if args.seed < 0 else [args.seed],
        audio_format="wav",
    )

    result = generate_music(
        dit_handler=dit_handler,
        llm_handler=llm_handler,
        params=params,
        config=config,
        save_dir=str(tmp_dir),
    )
    if not result.success or not result.audios:
        raise RuntimeError(f"ACE-Step generation failed: {result.error or result.status_message}")

    generated = Path(result.audios[0]["path"])
    if not generated.exists():
        raise FileNotFoundError(f"Generated audio missing: {generated}")
    shutil.copy2(generated, out_path)
    shutil.rmtree(tmp_dir, ignore_errors=True)

    payload = {
        "audio_path": str(out_path),
        "language": args.language,
        "duration": args.duration,
        "bpm": args.bpm,
        "thinking": use_thinking,
        "seed": result.audios[0].get("params", {}).get("seed", args.seed),
    }
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
