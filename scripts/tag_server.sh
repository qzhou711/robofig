#!/usr/bin/env bash
# 启动本地视觉模型服务（llama-server，只监听本机）。
# 用法：bash scripts/tag_server.sh [2B|4B]    日志：logs/tag_server.log
# -np 1 --cache-ram 0：单槽位、不在内存里缓存历史提示词（默认 8GB 缓存 + 多槽位曾导致内存涨到 11GB 被 OOM 杀掉）
set -euo pipefail
SIZE=${1:-4B}
DIR=~/models/qwen3-vl-$SIZE
ROOT=$(cd "$(dirname "$0")/.." && pwd)
THREADS=$(nproc)

exec ~/tools/llama.cpp/build/bin/llama-server \
  -m "$DIR/Qwen3VL-$SIZE-Instruct-Q4_K_M.gguf" \
  --mmproj "$DIR/mmproj-Qwen3VL-$SIZE-Instruct-Q8_0.gguf" \
  --host 127.0.0.1 --port 8080 -c 8192 -t "$THREADS" -np 1 --cache-ram 0 --no-webui \
  >> "$ROOT/logs/tag_server.log" 2>&1
