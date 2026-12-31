"""Isolated stable-ts + faster-whisper forced-alignment worker.

Locks ground-truth lyric lines from plan.json onto exact vocal word timestamps
in the generated audio so karaoke highlighting tracks the real singing voice.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Force-align lyrics to vocal audio")
    parser.add_argument("--audio", required=True, help="Path to vocal WAV/FLAC/MP3")
    parser.add_argument("--lines-json", required=True, help="Path to JSON array of lyric line strings")
    parser.add_argument("--language", default="en", help="Language code (en, ko, ...)")
    parser.add_argument("--model", default="base", help="Whisper model size (tiny, base, small)")
    parser.add_argument("--device", default="cpu", help="cpu or cuda")
    parser.add_argument("--output", required=True, help="Destination JSON path for word timings")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    import stable_whisper

    lines: list[str] = json.loads(Path(args.lines_json).read_text(encoding="utf-8"))
    full_text = "\n".join(line.strip() for line in lines if line.strip())

    compute_type = "float16" if args.device == "cuda" else "int8"
    model = stable_whisper.load_faster_whisper(
        args.model,
        device=args.device,
        compute_type=compute_type,
    )
    result = model.align(
        str(Path(args.audio).resolve()),
        full_text,
        language=args.language,
        original_split=True,
    )

    words_out: list[dict[str, object]] = []
    if result is not None:
        for seg in result.segments:
            for w in getattr(seg, "words", []) or []:
                token = str(w.word).strip()
                if not token:
                    continue
                start = max(0.0, float(w.start))
                end = max(start + 0.05, float(w.end))
                words_out.append({"text": token, "start_sec": round(start, 3), "end_sec": round(end, 3)})

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({"words": words_out}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(out_path), "word_count": len(words_out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
