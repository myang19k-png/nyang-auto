"""CLI subcommands for automated affiliate product inbox & queue management."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from nyang_auto.inbox import (
    DEFAULT_INBOX_PATH,
    init_inbox,
    stage_inbox_jobs,
    summarize_inbox,
    sync_inbox_statuses,
)


def _cmd_inbox_init(args: argparse.Namespace) -> int:
    path = init_inbox(Path(args.inbox))
    print(json.dumps({"inbox": str(path), "exists": path.exists()}, ensure_ascii=False, indent=2))
    return 0


def _cmd_inbox_status(args: argparse.Namespace) -> int:
    summary = summarize_inbox(
        inbox_path=Path(args.inbox),
        jobs_dir=Path(args.jobs_dir),
        outputs_dir=Path(args.output_dir),
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _cmd_inbox_stage(args: argparse.Namespace) -> int:
    res = stage_inbox_jobs(
        inbox_path=Path(args.inbox),
        jobs_dir=Path(args.jobs_dir),
        limit=args.limit,
        locale_filter=args.locale or None,
    )
    print(json.dumps(asdict(res), ensure_ascii=False, indent=2))
    return 0


def _cmd_inbox_sync(args: argparse.Namespace) -> int:
    marked = sync_inbox_statuses(
        inbox_path=Path(args.inbox),
        outputs_dir=Path(args.output_dir),
    )
    print(json.dumps({"marked_done": marked, "count": len(marked)}, ensure_ascii=False, indent=2))
    return 0


def register_inbox_subcommands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p_init = sub.add_parser("inbox-init", help="Initialize starter jobs/affiliate_inbox.csv")
    p_init.add_argument("inbox", nargs="?", default=str(DEFAULT_INBOX_PATH))
    p_init.set_defaults(func=_cmd_inbox_init)

    p_stat = sub.add_parser("inbox-status", help="Show inbox queue counts and unproduced jobs")
    p_stat.add_argument("inbox", nargs="?", default=str(DEFAULT_INBOX_PATH))
    p_stat.add_argument("--jobs-dir", default="jobs")
    p_stat.add_argument("--output-dir", default="outputs")
    p_stat.set_defaults(func=_cmd_inbox_status)

    p_stg = sub.add_parser("inbox-stage", help="Stage pending CSV rows into validated jobs/<id>/plan.json")
    p_stg.add_argument("inbox", nargs="?", default=str(DEFAULT_INBOX_PATH))
    p_stg.add_argument("--jobs-dir", default="jobs")
    p_stg.add_argument("--limit", type=int, default=2, help="Max pending rows to stage per run")
    p_stg.add_argument("--locale", choices=["en-US", "ko-KR"], default="")
    p_stg.set_defaults(func=_cmd_inbox_stage)

    p_sync = sub.add_parser("inbox-sync", help="Mark staged inbox rows as done after rendering")
    p_sync.add_argument("inbox", nargs="?", default=str(DEFAULT_INBOX_PATH))
    p_sync.add_argument("--output-dir", default="outputs")
    p_sync.set_defaults(func=_cmd_inbox_sync)
