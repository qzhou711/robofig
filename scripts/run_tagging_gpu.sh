#!/usr/bin/env bash
# 用本地 3090（经 SSH 反向隧道到 127.0.0.1:18080）打标签；隧道断开时等待重连后续跑。
# 后台启动：setsid -f bash scripts/run_tagging_gpu.sh [模型名] [输出文件] > logs/tagging_gpu.log 2>&1 < /dev/null
#   默认写 data/meta/tags.jsonl；和 CPU 4B 结果对比时指定另一个文件，如 data/meta/tags_30b.jsonl
set -uo pipefail
MODEL=${1:-qwen3-vl-30b-a3b}
OUT=${2:-}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
for round in $(seq 50); do
  until curl -sf http://127.0.0.1:18080/health >/dev/null; do
    echo "[gpu] 3090 不在线，60 秒后重试 $(date -Is)"; sleep 60
  done
  if .venv/bin/python -m robofig tag --url http://127.0.0.1:18080 --model "$MODEL" ${OUT:+--out "$OUT"}; then
    echo "[gpu] done $(date -Is)"; exit 0
  fi
  sleep 30
done
echo "[gpu] gave up"; exit 1
