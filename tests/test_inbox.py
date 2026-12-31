"""Unit tests for affiliate_inbox.csv automated product queue staging & sync."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from nyang_auto.cli import main as cli_main
from nyang_auto.inbox import (
    INBOX_COLUMNS,
    init_inbox,
    stage_inbox_jobs,
    summarize_inbox,
    sync_inbox_statuses,
)
from nyang_auto.schema import load_job_plan


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(INBOX_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in INBOX_COLUMNS})


def test_init_inbox_creates_starter_csv_without_overwriting(tmp_path: Path) -> None:
    inbox = tmp_path / "affiliate_inbox.csv"
    init_inbox(inbox)
    assert inbox.exists()
    first = inbox.read_text(encoding="utf-8")
    assert "product_name" in first

    inbox.write_text(first + "#marker\n", encoding="utf-8")
    init_inbox(inbox)
    assert "#marker" in inbox.read_text(encoding="utf-8")


def test_stage_inbox_jobs_creates_valid_plans_and_deduplicates(tmp_path: Path) -> None:
    inbox = tmp_path / "affiliate_inbox.csv"
    jobs_dir = tmp_path / "jobs"
    _write_csv(
        inbox,
        [
            {
                "status": "pending",
                "locale": "ko-KR",
                "product_name": "무선 미니 핸디 청소기",
                "affiliate_url": "https://link.coupang.com/a/mini-vac",
                "hub_slug": "mini-vac",
            },
            {
                "status": "pending",
                "locale": "ko-KR",
                "product_name": "중복 청소기 테스트",
                "affiliate_url": "https://link.coupang.com/a/mini-vac",
                "hub_slug": "mini-vac",
            },
            {
                "status": "pending",
                "locale": "en-US",
                "product_name": "Portable Espresso Maker",
                "affiliate_url": "https://amzn.to/espresso-demo",
                "hub_slug": "portable-espresso",
                "highlights": "Brew anywhere | USB-C rechargeable | Fits cup holders",
            },
        ],
    )

    res = stage_inbox_jobs(inbox_path=inbox, jobs_dir=jobs_dir, limit=2)
    assert len(res.staged_jobs) == 2
    assert res.skipped_duplicates == ["mini-vac"]
    assert res.remaining_pending == 0

    for jid in res.staged_jobs:
        plan = load_job_plan(jobs_dir / jid / "plan.json")
        assert len(plan.lyrics) == 4
        assert plan.resolved_disclosure()


def test_sync_inbox_statuses_marks_completed_jobs_done(tmp_path: Path) -> None:
    inbox = tmp_path / "affiliate_inbox.csv"
    jobs_dir = tmp_path / "jobs"
    outputs_dir = tmp_path / "outputs"
    _write_csv(
        inbox,
        [
            {
                "status": "pending",
                "locale": "en-US",
                "product_name": "Desk Cable Tray",
                "affiliate_url": "https://amzn.to/cable-tray",
                "hub_slug": "cable-tray",
            }
        ],
    )

    res = stage_inbox_jobs(inbox_path=inbox, jobs_dir=jobs_dir, limit=1)
    jid = res.staged_jobs[0]

    # Before rendering: still staged
    assert sync_inbox_statuses(inbox, outputs_dir) == []

    # Simulate rendered outputs
    job_out = outputs_dir / jid
    job_out.mkdir(parents=True, exist_ok=True)
    (job_out / f"{jid}.mp4").write_bytes(b"fake-mp4")
    (job_out / "publish_pack.json").write_text("{}", encoding="utf-8")

    marked = sync_inbox_statuses(inbox, outputs_dir)
    assert marked == [jid]

    summary = summarize_inbox(inbox, jobs_dir, outputs_dir)
    assert summary["inbox_counts"]["done"] == 1
    assert summary["unproduced_jobs"] == []


def test_cli_inbox_status_json(tmp_path: Path, capsys) -> None:
    inbox = init_inbox(tmp_path / "inbox.csv")
    rc = cli_main(["inbox-status", str(inbox), "--jobs-dir", str(tmp_path / "jobs"), "--output-dir", str(tmp_path / "out")])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["inbox_exists"] is True
    assert payload["inbox_counts"]["example"] == 2
