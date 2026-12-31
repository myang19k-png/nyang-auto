"""Unit tests for resumable batch queue runner and auto-retry behavior."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from nyang_auto.batch import BatchMode, discover_plan_files, run_batch
from nyang_auto.schema import JobPlan


def _write_plan(folder: Path, job_id: str, locale: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    plan_path = folder / "plan.json"
    data: dict[str, Any] = {
        "job_id": job_id,
        "locale": locale,
        "product": {
            "name": f"Product {job_id}",
            "short_name": f"Item {job_id}",
            "affiliate_url": f"https://example.com/{job_id}",
            "program": "coupang" if locale == "ko-KR" else "later",
        },
        "audio": {"bpm": 124, "duration_sec": 8.0},
        "publish": {"title": f"Title {job_id}", "caption": "Desc"},
        "lyrics": [{"text": "Hook line", "start_sec": 0.4, "end_sec": 4.0}],
    }
    plan_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return plan_path


def test_discover_plan_files_filters_locale_and_limit(tmp_path: Path) -> None:
    jobs_dir = tmp_path / "jobs"
    _write_plan(jobs_dir / "a_en", "a_en", "en-US")
    _write_plan(jobs_dir / "b_ko", "b_ko", "ko-KR")
    _write_plan(jobs_dir / "c_en", "c_en", "en-US")

    en_only = discover_plan_files(jobs_dir, locale_filter="en-US")
    assert [p.job_id for _, p in en_only] == ["a_en", "c_en"]

    limited = discover_plan_files(jobs_dir, limit=2)
    assert len(limited) == 2

    manifest = tmp_path / "queue.json"
    manifest.write_text(json.dumps({"jobs": ["jobs/b_ko/plan.json"]}), encoding="utf-8")
    from_manifest = discover_plan_files(manifest)
    assert [p.job_id for _, p in from_manifest] == ["b_ko"]


def test_run_batch_retries_alignment_warning_skips_existing_and_isolates_failure(
    tmp_path: Path,
) -> None:
    jobs_dir = tmp_path / "jobs"
    out_dir = tmp_path / "outputs"
    _write_plan(jobs_dir / "01_existing", "01_existing", "en-US")
    _write_plan(jobs_dir / "02_retry", "02_retry", "ko-KR")
    _write_plan(jobs_dir / "03_fail", "03_fail", "en-US")

    # Pre-create existing outputs for 01_existing
    existing_out = out_dir / "01_existing"
    existing_out.mkdir(parents=True)
    (existing_out / "01_existing.mp4").write_bytes(b"fake")
    (existing_out / "publish_pack.json").write_text("{}", encoding="utf-8")

    seen_seeds: list[tuple[str, int]] = []

    def fake_executor(
        _plan_path: Path,
        plan: JobPlan,
        output_dir: Path,
        _mode: BatchMode,
        seed: int,
        *_rest: Any,
    ) -> tuple[Path, Path, tuple[str, ...], int | None]:
        seen_seeds.append((plan.job_id, seed))
        if plan.job_id == "03_fail":
            raise RuntimeError("simulated gpu error")
        job_out = output_dir / plan.job_id
        job_out.mkdir(parents=True, exist_ok=True)
        vid = job_out / f"{plan.job_id}.mp4"
        pack = job_out / "publish_pack.json"
        vid.write_bytes(b"mp4")
        pack.write_text("{}", encoding="utf-8")
        # Trigger warning on first attempt of 02_retry, clean on second attempt
        retry_calls = sum(1 for jid, _ in seen_seeds if jid == "02_retry")
        warnings = ("line[3] clamped near track end",) if retry_calls == 1 else ()
        return vid, pack, warnings, seed

    summary = run_batch(
        source=jobs_dir,
        output_dir=out_dir,
        mode="produce",
        skip_existing=True,
        base_seed=2027,
        max_retries=1,
        executor=fake_executor,
    )

    assert summary.total == 3
    assert summary.skipped == 1
    assert summary.succeeded == 1
    assert summary.failed == 1

    by_id = {item.job_id: item for item in summary.results}
    assert by_id["01_existing"].status == "skipped"
    assert by_id["02_retry"].status == "succeeded"
    assert by_id["02_retry"].attempts == 2
    assert by_id["02_retry"].alignment_warnings == ()
    assert by_id["03_fail"].status == "failed"
    assert "simulated gpu error" in by_id["03_fail"].error

    # Verify seed incremented on retry
    retry_seeds = [seed for jid, seed in seen_seeds if jid == "02_retry"]
    assert len(retry_seeds) == 2
    assert retry_seeds[1] == retry_seeds[0] + 1

    # Verify persisted reports
    report = json.loads((out_dir / "batch_report.json").read_text(encoding="utf-8"))
    assert report["succeeded"] == 1
    history_lines = (out_dir / "run_history.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(history_lines) == 1
