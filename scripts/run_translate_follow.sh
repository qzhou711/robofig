#!/usr/bin/env bash
# 跟着打标签一起翻译：反复翻译新打好的标签，等打标签结束后再翻最后一轮。
#   setsid -f bash scripts/run_translate_follow.sh data/meta/tags_qwen4.jsonl logs/tagging_gpu.log > logs/translate.log 2>&1 < /dev/null
set -uo pipefail
TAGS=$1; TAGLOG=$2
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
while :; do
  finished=0; grep -qE "^\[gpu\] (done|gave up)" "$TAGLOG" && finished=1
  .venv/bin/python -m robofig translate --out "$TAGS" --url http://127.0.0.1:18080 || sleep 60
  [ $finished = 1 ] && { echo "[follow] done $(date -Is)"; exit 0; }
  sleep 60
done
