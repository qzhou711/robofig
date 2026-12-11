#!/usr/bin/env bash
# 一次性：用改进后的图注识别重新抽取之前失败的论文（已成功的不动），等扩充流水线结束后再补标注 / 评分 / 翻译
set -uo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python; G=http://127.0.0.1:18080
echo "== extract $(date -Is)"; $PY -m robofig extract
echo "== thumbs $(date -Is)"; $PY -m robofig thumbs
until grep -q "expand v2 done" logs/expand_v2.log; do sleep 60; done
echo "== topics $(date -Is)"; $PY -m robofig topics
echo "== tag $(date -Is)"; $PY -m robofig tag --url $G --model qwen4-35b-a3b || echo "!! tag failed"
echo "== score $(date -Is)"; $PY -m robofig score --url $G || echo "!! score failed"
echo "== translate $(date -Is)"; $PY -m robofig translate --url $G || echo "!! translate failed"
echo "== cites $(date -Is)"; $PY -m robofig cites || echo "!! cites failed"
echo "== gallery $(date -Is)"; $PY -m robofig gallery
echo "== reextract done $(date -Is)"
