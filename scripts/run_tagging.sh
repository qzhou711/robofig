#!/usr/bin/env bash
# 全量看图打标签（长时间后台任务）：启动模型服务 -> python -m robofig tag -> 关闭服务。
# 后台启动（退出登录也继续）：
#   setsid -f bash scripts/run_tagging.sh 4B > logs/tagging.log 2>&1 < /dev/null
# 查看进度：tail -f logs/tagging.log      中途停止：pkill -f run_tagging.sh; pkill llama-server
# 服务崩溃时自动重启并续跑（最多 20 轮）；手动中断后重新执行也会续跑（已打标签的跳过）。
# 注意：运行中不要修改本文件（bash 边读边执行）。
set -uo pipefail
SIZE=${1:-4B}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
SERVER=""
trap '[ -n "$SERVER" ] && kill $SERVER 2>/dev/null' EXIT

for round in $(seq 20); do
  echo "[run_tagging] round $round $(date -Is)"
  bash scripts/tag_server.sh "$SIZE" &
  SERVER=$!
  for _ in $(seq 180); do
    curl -sf http://127.0.0.1:8080/health >/dev/null && break
    sleep 2
  done
  if .venv/bin/python -m robofig tag --model "qwen3-vl-$SIZE"; then
    echo "[run_tagging] done $(date -Is)"; exit 0
  fi
  kill $SERVER 2>/dev/null; wait $SERVER 2>/dev/null; SERVER=""
  sleep 30
done
echo "[run_tagging] gave up after 20 rounds"; exit 1
