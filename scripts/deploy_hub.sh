#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

MODE="${1:-preview}"
PROJECT_NAME="${2:-nyang-auto-hub}"

export PYTHONPATH="$ROOT_DIR/src"
python3 -m nyang_auto build-hub jobs -o site

case "$MODE" in
  preview)
    echo "Serving static bio link hub at http://127.0.0.1:8788 (Ctrl+C to stop)"
    python3 -m http.server 8788 --bind 127.0.0.1 --directory site
    ;;
  cloudflare)
    if ! command -v wrangler >/dev/null 2>&1; then
      echo "wrangler not found. Install via: npm i -g wrangler && wrangler login" >&2
      exit 1
    fi
    wrangler pages deploy site --project-name "$PROJECT_NAME"
    ;;
  build)
    echo "Built static bio link hub in $ROOT_DIR/site"
    ;;
  *)
    echo "Usage: $0 [preview|build|cloudflare] [cloudflare_project_name]" >&2
    exit 1
    ;;
esac
