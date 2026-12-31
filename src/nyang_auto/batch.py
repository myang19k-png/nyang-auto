"""Resumable batch runner for processing multiple job plans sequentially."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from nyang_auto.align_lyrics import align_plan_lyrics, detect_alignment_warnings
from nyang_auto.music_acestep import generate_acestep_track
from nyang_auto.renderer import render_job
from nyang_auto.schema import JobPlan, Locale, load_job_plan

BatchMode = Literal["produce", "render"]


@dataclass(frozen=True)
class BatchItemResult:
    job_id: str
    locale: str
    plan_path: str
    status: Literal["succeeded", "skipped", "failed"]
    attempts: int
    duration_sec: float
    seed: int | None = None
    video_path: str = ""
    publish_pack_path: str = ""
    alignment_warnings: tuple[str, ...] = ()
    error: str = ""


@dataclass(frozen=True)
class BatchSummary:
    started_at: str
    finished_at: str
    mode: BatchMode
    total: int
    succeeded: int
    skipped: int
    failed: int
    results: tuple[BatchItemResult, ...]


def discover_plan_files(
    source: Path,
    locale_filter: Locale | None = None,
    limit: int | None = None,
) -> list[tuple[Path, JobPlan]]:
    """Discover and validate plan.json files from a directory or queue manifest."""
    candidates: list[Path] = []
    if source.is_dir():
        candidates = sorted(source.glob("**/plan.json"))
    elif source.is_file() and source.suffix == ".json":
        raw = json.loads(source.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and "jobs" in raw and isinstance(raw["jobs"], list):
            for entry in raw["jobs"]:
                p = Path(str(entry))
                if not p.is_absolute():
                    p = (source.parent / p).resolve()
                candidates.append(p)
        else:
            candidates = [source]
    else:
        raise FileNotFoundError(f"Batch source not found: {source}")

    matched: list[tuple[Path, JobPlan]] = []
    for plan_path in candidates:
        plan = load_job_plan(plan_path)
        if locale_filter and plan.locale != locale_filter:
            continue
        matched.append((plan_path, plan))
        if limit is not None and len(matched) >= limit:
            break
    return matched


def _default_execute_job(
    plan_path: Path,
    plan: JobPlan,
    output_dir: Path,
    mode: BatchMode,
    seed: int,
    steps: int,
    thinking: bool | None,
    lm_model: str,
    whisper_model: str,
    align_device: str,
    hub_base_url: str,
) -> tuple[Path, Path, tuple[str, ...], int | None]:
    """Run one job in either `produce` (GPU vocal + align + render) or `render` mode."""
    if mode == "render":
        artifacts = render_job(
            plan,
            output_dir=output_dir,
            plan_dir=plan_path.parent,
            hub_base_url=hub_base_url,
        )
        return artifacts.video_path, artifacts.publish_pack_path, (), None

    raw_data = json.loads(plan_path.read_text(encoding="utf-8"))
    job_out = output_dir / plan.job_id
    audio_path = job_out / "track_acestep.wav"
    music = generate_acestep_track(
        plan=plan,
        output_path=audio_path,
        seed=seed,
        steps=steps,
        thinking=thinking,
        lm_model=lm_model,
    )
    synced_plan_path = job_out / "plan_synced.json"
    align_plan_lyrics(
        plan=plan,
        raw_plan_data=raw_data,
        audio_path=music.audio_path,
        synced_plan_out=synced_plan_path,
        whisper_model=whisper_model,
        device=align_device,
    )
    render_plan = load_job_plan(synced_plan_path)
    artifacts = render_job(
        render_plan,
        output_dir=output_dir,
        plan_dir=plan_path.parent,
        hub_base_url=hub_base_url,
    )
    synced_raw = json.loads(synced_plan_path.read_text(encoding="utf-8"))
    warnings = tuple(
        detect_alignment_warnings(
            synced_raw.get("lyrics", []),
            total_duration_sec=render_plan.audio.duration_sec,
        )
    )
    return artifacts.video_path, artifacts.publish_pack_path, warnings, music.seed


ExecutorFn = Callable[
    [Path, JobPlan, Path, BatchMode, int, int, bool | None, str, str, str, str],
    tuple[Path, Path, tuple[str, ...], int | None],
]


def run_batch(
    source: Path,
    output_dir: Path,
    mode: BatchMode = "produce",
    locale_filter: Locale | None = None,
    limit: int | None = None,
    skip_existing: bool = True,
    base_seed: int = 2027,
    max_retries: int = 1,
    steps: int = 8,
    thinking: bool | None = None,
    lm_model: str = "acestep-5Hz-lm-0.6B",
    whisper_model: str = "base",
    align_device: str = "cpu",
    hub_base_url: str = "",
    executor: ExecutorFn | None = None,
) -> BatchSummary:
    """Execute discovered jobs sequentially with skip-existing and alignment retry."""
    started_at = datetime.now(UTC).isoformat()
    run_fn = executor or _default_execute_job
    jobs = discover_plan_files(source, locale_filter=locale_filter, limit=limit)

    results: list[BatchItemResult] = []
    for idx, (plan_path, plan) in enumerate(jobs):
        expected_video = output_dir / plan.job_id / f"{plan.job_id}.mp4"
        expected_pack = output_dir / plan.job_id / "publish_pack.json"
        if skip_existing and expected_video.exists() and expected_pack.exists():
            results.append(
                BatchItemResult(
                    job_id=plan.job_id,
                    locale=plan.locale,
                    plan_path=str(plan_path),
                    status="skipped",
                    attempts=0,
                    duration_sec=0.0,
                    video_path=str(expected_video),
                    publish_pack_path=str(expected_pack),
                )
            )
            continue

        t0 = time.monotonic()
        attempts = 0
        last_error = ""
        final_video = ""
        final_pack = ""
        final_warnings: tuple[str, ...] = ()
        final_seed: int | None = None
        succeeded = False

        max_attempts = max(1, 1 + max_retries)
        for attempt in range(max_attempts):
            attempts = attempt + 1
            attempt_seed = base_seed + idx * 100 + attempt if base_seed >= 0 else -1
            try:
                video_p, pack_p, warnings, used_seed = run_fn(
                    plan_path,
                    plan,
                    output_dir,
                    mode,
                    attempt_seed,
                    steps,
                    thinking,
                    lm_model,
                    whisper_model,
                    align_device,
                    hub_base_url,
                )
                final_video = str(video_p)
                final_pack = str(pack_p)
                final_warnings = warnings
                final_seed = used_seed
                last_error = ""
                succeeded = True
                # Retry automatically with next seed if vocal alignment warned
                if warnings and mode == "produce" and attempt + 1 < max_attempts:
                    continue
                break
            except (ValueError, OSError, RuntimeError) as exc:
                last_error = str(exc)
                succeeded = False

        elapsed = round(time.monotonic() - t0, 2)
        results.append(
            BatchItemResult(
                job_id=plan.job_id,
                locale=plan.locale,
                plan_path=str(plan_path),
                status="succeeded" if succeeded else "failed",
                attempts=attempts,
                duration_sec=elapsed,
                seed=final_seed,
                video_path=final_video,
                publish_pack_path=final_pack,
                alignment_warnings=final_warnings,
                error=last_error,
            )
        )

    finished_at = datetime.now(UTC).isoformat()
    summary = BatchSummary(
        started_at=started_at,
        finished_at=finished_at,
        mode=mode,
        total=len(results),
        succeeded=sum(1 for r in results if r.status == "succeeded"),
        skipped=sum(1 for r in results if r.status == "skipped"),
        failed=sum(1 for r in results if r.status == "failed"),
        results=tuple(results),
    )
    write_batch_report(summary, output_dir=output_dir)
    return summary


def write_batch_report(summary: BatchSummary, output_dir: Path) -> Path:
    """Persist latest batch_report.json and append one line to run_history.jsonl."""
    output_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = asdict(summary)
    report_path = output_dir / "batch_report.json"
    report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    history_path = output_dir / "run_history.jsonl"
    compact = {
        "started_at": summary.started_at,
        "finished_at": summary.finished_at,
        "mode": summary.mode,
        "total": summary.total,
        "succeeded": summary.succeeded,
        "skipped": summary.skipped,
        "failed": summary.failed,
    }
    with history_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(compact, ensure_ascii=False) + "\n")
    return report_path
