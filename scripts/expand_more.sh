#!/usr/bin/env bash
# 扩充第二批：等第一批流水线结束 -> CoRL/RSS 往年 + ML/CV 顶会机器人论文：收集（含模型复核）-> 下载 -> 抽图 -> 缩略图 -> 主题
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
until grep -q "== pipeline done" logs/expand_tier1.log; do sleep 60; done
HF="iclr2026 iclr2025 neurips2025 icml2025 cvpr2026 cvpr2025 iccv2025"
OLD="corl2020 corl2019 rss2022 rss2021"
echo "== collect $(date -Is)"; .venv/bin/python -m robofig collect --keys $HF || echo "!! collect failed"
for s in download extract thumbs topics; do
  echo "== $s $(date -Is)"; .venv/bin/python -m robofig $s --keys $OLD $HF || echo "!! $s failed"
done
echo "== pipeline done $(date -Is)"
