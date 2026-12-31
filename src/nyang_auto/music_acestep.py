"""Subprocess adapter for local GPU vocal music generation via ACE-Step 1.5."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from nyang_auto.schema import JobPlan, Locale

LOCALE_TO_VOCAL_LANG: dict[Locale, str] = {
    "en-US": "en",
    "ko-KR": "ko",
}

# Non-English vocals benefit strongly from lightweight 0.6B 5Hz LM lyric planning.
DEFAULT_THINKING_LOCALES: frozenset[Locale] = frozenset({"ko-KR"})
DEFAULT_LM_MODEL: str = "acestep-5Hz-lm-0.6B"

DEFAULT_ACESTEP_ROOT = Path("tools/ACE-Step-1.5")
DEFAULT_WORKER_SCRIPT = Path("scripts/acestep_worker.py")


@dataclass(frozen=True)
class MusicGenerationResult:
    audio_path: Path
    language: str
    duration_sec: float
    bpm: int
    thinking: bool
    seed: int


def format_acestep_lyrics(plan: JobPlan) -> str:
    """Format JobPlan lyric lines with ACE-Step structural tags.

    Splitting 4+ lines into [Verse] and [Chorus] discourages turbo models
    from looping the opening line instead of singing through every line.
    """
    lines = [line.text.strip() for line in plan.lyrics if line.text.strip()]
    if len(lines) >= 4:
        split_at = len(lines) // 2
        verse = "\n".join(lines[:split_at])
        chorus = "\n".join(lines[split_at:])
        return f"[Verse]\n{verse}\n\n[Chorus]\n{chorus}"
    return "[Chorus]\n" + "\n".join(lines)


def resolve_vocal_language(locale: Locale) -> str:
    return LOCALE_TO_VOCAL_LANG[locale]


def resolve_thinking_mode(locale: Locale, explicit: bool | None) -> bool:
    """Resolve whether 5Hz LM planner should run (auto-enabled for ko-KR)."""
    if explicit is not None:
        return explicit
    return locale in DEFAULT_THINKING_LOCALES


def generate_acestep_track(
    plan: JobPlan,
    output_path: Path,
    acestep_root: Path = DEFAULT_ACESTEP_ROOT,
    worker_script: Path = DEFAULT_WORKER_SCRIPT,
    seed: int = -1,
    steps: int = 8,
    thinking: bool | None = None,
    lm_model: str = DEFAULT_LM_MODEL,
) -> MusicGenerationResult:
    """Invoke ACE-Step 1.5 in its isolated GPU venv and return generated WAV metadata."""
    acestep_dir = acestep_root.resolve()
    venv_python = acestep_dir / ".venv" / "bin" / "python"
    if not venv_python.exists():
        raise FileNotFoundError(
            f"ACE-Step venv python not found at {venv_python}. "
            f"Run `cd {acestep_dir} && uv sync` first."
        )
    worker = worker_script.resolve()
    if not worker.exists():
        raise FileNotFoundError(f"ACE-Step worker script not found: {worker}")

    language = resolve_vocal_language(plan.locale)
    lyrics_block = format_acestep_lyrics(plan)
    use_thinking = resolve_thinking_mode(plan.locale, thinking)

    cmd = [
        str(venv_python),
        str(worker),
        "--project-root",
        str(acestep_dir),
        "--caption",
        plan.audio.style_prompt,
        "--lyrics",
        lyrics_block,
        "--language",
        language,
        "--bpm",
        str(plan.audio.bpm),
        "--duration",
        f"{plan.audio.duration_sec:.2f}",
        "--seed",
        str(seed),
        "--steps",
        str(steps),
        "--lm-model",
        lm_model,
        "--output",
        str(output_path.resolve()),
    ]
    if use_thinking:
        cmd.append("--thinking")

    proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"ACE-Step worker failed (exit {proc.returncode}):\n{proc.stderr.strip()}"
        )

    last_line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.strip().startswith("{")), "")
    if not last_line:
        raise RuntimeError(f"ACE-Step worker produced no JSON output:\n{proc.stdout}")

    data = json.loads(last_line)
    return MusicGenerationResult(
        audio_path=Path(data["audio_path"]),
        language=str(data["language"]),
        duration_sec=float(data["duration"]),
        bpm=int(data["bpm"]),
        thinking=bool(data["thinking"]),
        seed=int(data["seed"]),
    )
