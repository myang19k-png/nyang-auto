"""Forced-alignment adapter mapping stable-ts word timings back onto plan.json."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nyang_auto.music_acestep import resolve_vocal_language
from nyang_auto.schema import JobPlan

DEFAULT_ALIGNER_VENV = Path("tools/aligner-venv")
DEFAULT_ALIGN_WORKER = Path("scripts/align_worker.py")


@dataclass(frozen=True)
class AlignedWord:
    text: str
    start_sec: float
    end_sec: float


def _normalize_token(token: str) -> str:
    return re.sub(r"[^\w가-힣]", "", token.lower())


def map_words_to_lines(
    line_texts: list[str],
    aligned_words: list[AlignedWord],
    total_duration_sec: float,
) -> list[dict[str, Any]]:
    """Distribute aligned word timestamps across original lyric lines cleanly."""
    if not line_texts:
        return []

    # Build expected token counts per line
    line_tokens: list[list[str]] = [
        [tok for tok in line.strip().split() if tok] for line in line_texts
    ]
    total_expected = sum(len(toks) for toks in line_tokens)
    if not aligned_words or total_expected == 0:
        # Clean even fallback if alignment produced no words
        span = max(1.0, total_duration_sec - 0.6) / len(line_texts)
        return [
            {
                "text": text,
                "start_sec": round(0.3 + idx * span, 3),
                "end_sec": round(0.3 + (idx + 1) * span - 0.1, 3),
            }
            for idx, text in enumerate(line_texts)
        ]

    # Walk aligned words matching expected line word counts proportionally
    result_lines: list[dict[str, Any]] = []
    word_cursor = 0
    total_aligned = len(aligned_words)

    for idx, (raw_text, toks) in enumerate(zip(line_texts, line_tokens, strict=True)):
        if idx == len(line_texts) - 1:
            slice_words = aligned_words[word_cursor:]
        else:
            take = max(1, round(total_aligned * (len(toks) / total_expected)))
            # Nudge boundary by +/-1 if exact normalized word matches next line start
            end_idx = min(total_aligned, word_cursor + take)
            next_first = _normalize_token(line_tokens[idx + 1][0]) if line_tokens[idx + 1] else ""
            if next_first and end_idx < total_aligned:
                for delta in (0, -1, 1):
                    cand = end_idx + delta
                    if word_cursor < cand < total_aligned and _normalize_token(aligned_words[cand].text) == next_first:
                        end_idx = cand
                        break
            slice_words = aligned_words[word_cursor:end_idx]
            word_cursor = end_idx

        if slice_words:
            start_sec = slice_words[0].start_sec
            end_sec = max(start_sec + 0.3, slice_words[-1].end_sec)
            result_lines.append(
                {
                    "text": raw_text,
                    "start_sec": round(start_sec, 3),
                    "end_sec": round(end_sec, 3),
                    "words": [
                        {
                            "text": w.text,
                            "start_sec": round(w.start_sec, 3),
                            "end_sec": round(w.end_sec, 3),
                        }
                        for w in slice_words
                    ],
                }
            )
        else:
            prev_end = result_lines[-1]["end_sec"] if result_lines else 0.3
            rem_lines = len(line_texts) - idx
            step = max(0.5, (total_duration_sec - prev_end - 0.2) / rem_lines)
            result_lines.append(
                {
                    "text": raw_text,
                    "start_sec": round(prev_end + 0.05, 3),
                    "end_sec": round(min(total_duration_sec - 0.1, prev_end + step), 3),
                }
            )

    return result_lines


def detect_alignment_warnings(
    mapped_lines: list[dict[str, Any]],
    total_duration_sec: float,
) -> list[str]:
    """Detect collapsed or end-clamped lyric lines (e.g. when a vocal skipped lines)."""
    warnings: list[str] = []
    for idx, line in enumerate(mapped_lines):
        start = float(line["start_sec"])
        end = float(line["end_sec"])
        if start >= total_duration_sec - 0.5:
            warnings.append(f"line[{idx}] clamped near track end ({start:.2f}s): '{line['text']}'")
        elif end - start < 0.45:
            warnings.append(f"line[{idx}] abnormally short ({end - start:.2f}s): '{line['text']}'")
    return warnings


def align_plan_lyrics(
    plan: JobPlan,
    raw_plan_data: dict[str, Any],
    audio_path: Path,
    synced_plan_out: Path,
    aligner_venv: Path = DEFAULT_ALIGNER_VENV,
    worker_script: Path = DEFAULT_ALIGN_WORKER,
    whisper_model: str = "base",
    device: str = "cpu",
) -> Path:
    """Run stable-ts forced alignment in isolated venv and write plan_synced.json."""
    venv_python = aligner_venv.resolve() / "bin" / "python"
    if not venv_python.exists():
        raise FileNotFoundError(
            f"Aligner venv python not found at {venv_python}. "
            "Install stable-ts + faster-whisper into tools/aligner-venv first."
        )
    worker = worker_script.resolve()
    if not worker.exists():
        raise FileNotFoundError(f"Align worker script not found: {worker}")

    synced_plan_out.parent.mkdir(parents=True, exist_ok=True)
    lines_json = synced_plan_out.parent / "_align_lines.json"
    words_json = synced_plan_out.parent / "_align_words.json"

    line_texts = [line.text for line in plan.lyrics]
    lines_json.write_text(json.dumps(line_texts, ensure_ascii=False, indent=2), encoding="utf-8")

    cmd = [
        str(venv_python),
        str(worker),
        "--audio",
        str(audio_path.resolve()),
        "--lines-json",
        str(lines_json.resolve()),
        "--language",
        resolve_vocal_language(plan.locale),
        "--model",
        whisper_model,
        "--device",
        device,
        "--output",
        str(words_json.resolve()),
    ]
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Align worker failed (exit {proc.returncode}):\n{proc.stderr.strip()}")

    raw_words = json.loads(words_json.read_text(encoding="utf-8")).get("words", [])
    aligned = [
        AlignedWord(
            text=str(w["text"]),
            start_sec=float(w["start_sec"]),
            end_sec=float(w["end_sec"]),
        )
        for w in raw_words
    ]

    synced_data = json.loads(json.dumps(raw_plan_data))
    synced_data.setdefault("audio", {})["audio_path"] = str(audio_path.resolve())
    synced_data["lyrics"] = map_words_to_lines(
        line_texts=line_texts,
        aligned_words=aligned,
        total_duration_sec=plan.audio.duration_sec,
    )
    synced_plan_out.write_text(
        json.dumps(synced_data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    lines_json.unlink(missing_ok=True)
    words_json.unlink(missing_ok=True)
    return synced_plan_out
