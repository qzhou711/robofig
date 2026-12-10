#!/usr/bin/env bash
# 重判已有标签的 figure_role，再给新图打标签（新提示词），最后翻译。都在 3090 上跑。
set -euo pipefail
cd "$(dirname "$0")/.."
T=data/meta/tags_qwen4.jsonl
G=http://127.0.0.1:18080
.venv/bin/python -m robofig rerole --out $T --url $G
.venv/bin/python -m robofig tag --out $T --url $G --model qwen4-35b-a3b
.venv/bin/python -m robofig translate --out $T --url $G
echo "== chain done $(date -Is)"
