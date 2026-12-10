#!/usr/bin/env bash
# 一次性：按放宽后的标准（screen v2）重新收集 ML/CV 会议；OpenAlex 额度重置（00:00 UTC）后收集 2026 高引；然后跑完整流水线
set -uo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python; G=http://127.0.0.1:18080
HF="iclr2026 iclr2025 neurips2025 icml2025 cvpr2026 cvpr2025 iccv2025"
echo "== collect HF $(date -Is)"; $PY -m robofig collect --keys $HF || echo "!! collect HF failed"
until [ "$(date -u +%H)" = "00" ] || [ -e /tmp/claude-1001/rf_go ]; do sleep 60; done; sleep 120
echo "== collect top2026 $(date -Is)"; $PY -m robofig collect --keys top2026 || echo "!! collect top2026 failed"
for s in download extract thumbs topics; do echo "== $s $(date -Is)"; $PY -m robofig $s --keys $HF top2026 || echo "!! $s failed"; done
echo "== tag $(date -Is)"; $PY -m robofig tag --url $G --model qwen4-35b-a3b || echo "!! tag failed"
echo "== score $(date -Is)"; $PY -m robofig score --url $G || echo "!! score failed"
echo "== translate $(date -Is)"; $PY -m robofig translate --url $G || echo "!! translate failed"
echo "== cites $(date -Is)"; $PY -m robofig cites || echo "!! cites failed"
echo "== gallery $(date -Is)"; $PY -m robofig gallery
echo "== expand v2 done $(date -Is)"
