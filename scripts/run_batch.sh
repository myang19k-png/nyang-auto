#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export PYTHONPATH="$ROOT_DIR/src"
python3 -m nyang_auto batch "${@:-jobs}"
python3 -m nyang_auto build-hub jobs -o site

# Optional: set NYANG_AUTO_UPLOAD_YOUTUBE=1 (and optional NYANG_YOUTUBE_PRIVACY=unlisted)
# after running `nyang-auto youtube-auth` once.
if [[ "${NYANG_AUTO_UPLOAD_YOUTUBE:-0}" == "1" ]]; then
  python3 -m nyang_auto upload-youtube outputs \
    --privacy "${NYANG_YOUTUBE_PRIVACY:-unlisted}" \
    --limit "${NYANG_YOUTUBE_LIMIT:-5}"
fi
