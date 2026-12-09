#!/usr/bin/env bash
# 启动 llama-server 加载一个视觉模型，跑 bench.py，再关掉服务。
# 用法：bash run.sh 2B 768
set -euo pipefail
SIZE=${1:-2B}
MAX_SIDE=${2:-768}
DIR=~/models/qwen3-vl-$SIZE
HERE=$(cd "$(dirname "$0")" && pwd)

~/tools/llama.cpp/build/bin/llama-server \
  -m "$DIR/Qwen3VL-$SIZE-Instruct-Q4_K_M.gguf" \
  --mmproj "$DIR/mmproj-Qwen3VL-$SIZE-Instruct-Q8_0.gguf" \
  --host 127.0.0.1 --port 8080 -c 8192 -t 2 --no-webui \
  > "$HERE/results/server_$SIZE.log" 2>&1 &
PID=$!
trap 'kill $PID 2>/dev/null' EXIT

for _ in $(seq 120); do  # 等模型加载
  curl -sf http://127.0.0.1:8080/health >/dev/null && break
  sleep 2
done

~/research/robofig/.venv/bin/python "$HERE/bench.py" "qwen3-vl-$SIZE" --max-side "$MAX_SIDE"
