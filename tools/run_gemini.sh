#!/bin/sh
set -eu
repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo_dir"
exec env -i HOME="$HOME" PATH="/usr/bin:/bin" \
  LAB_RUN_ISOLATED=1 LAB_COST_PHASE="${LAB_COST_PHASE:-}" \
  LAB_REQUEST_INTERVAL="${LAB_REQUEST_INTERVAL:-4.2}" LAB_GEMINI_QUOTA=1 LLM_PROVIDER=openai \
  OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/ \
  MODEL_FAST="${LAB_MODEL_FAST:-gemini-3.1-flash-lite}" MODEL_STRONG="${LAB_MODEL_STRONG:-gemini-3.5-flash-lite}" \
  EMBED_MODEL= WORKERS=2 "$repo_dir/.venv/bin/python" "$@"
