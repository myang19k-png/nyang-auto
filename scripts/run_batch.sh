#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export PYTHONPATH="$ROOT_DIR/src"

# 1) Stage pending rows from jobs/affiliate_inbox.csv if present (deduplicated)
if [[ -f "$ROOT_DIR/jobs/affiliate_inbox.csv" ]]; then
  python3 -m nyang_auto inbox-stage "$ROOT_DIR/jobs/affiliate_inbox.csv" \
    --jobs-dir "$ROOT_DIR/jobs" \
    --limit "${NYANG_INBOX_LIMIT:-2}"
fi

# 2) Run resumable batch video production & rebuild bio link hub
python3 -m nyang_auto batch "${@:-jobs}"
python3 -m nyang_auto build-hub jobs -o site

# 3) Mark completed staged inbox rows as done
if [[ -f "$ROOT_DIR/jobs/affiliate_inbox.csv" ]]; then
  python3 -m nyang_auto inbox-sync "$ROOT_DIR/jobs/affiliate_inbox.csv" \
    --output-dir "$ROOT_DIR/outputs"
fi

# 4) Optional: set NYANG_AUTO_UPLOAD_YOUTUBE=1 (and optional NYANG_YOUTUBE_PRIVACY=unlisted)
# after running `nyang-auto youtube-auth` once.
if [[ "${NYANG_AUTO_UPLOAD_YOUTUBE:-0}" == "1" ]]; then
  python3 -m nyang_auto upload-youtube outputs \
    --privacy "${NYANG_YOUTUBE_PRIVACY:-unlisted}" \
    --limit "${NYANG_YOUTUBE_LIMIT:-5}"
fi
