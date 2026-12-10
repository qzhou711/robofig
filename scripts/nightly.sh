#!/usr/bin/env bash
# 每晚的慢任务（crontab：北京时间 02:00 = 18:00 UTC）。日志：logs/nightly.log
# 1. 引用数：DOI 批量刷新超过 14 天的；标题搜索每天最多补 60 篇（OpenAlex 免费额度）
# 2. 抓新会议：config/venues.yaml 里还没收集过的会议，每晚最多 1 个：收集 -> 下载 -> 抽图 -> 缩略图 -> 主题
# 3. 3090 在线时：给新图打标签、评分、翻译（不在线就跳过，下一晚再试）
# 4. 重新生成网站
# 用文件锁防止上一晚没跑完时重复启动；单步失败不影响后面的步骤。
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
exec 9>logs/nightly.lock
flock -n 9 || { echo "== $(date -Is) previous run still going, skip"; exit 0; }
PY=.venv/bin/python
GPU=http://127.0.0.1:18080
step() { echo "== $1 $(date -Is)"; }

echo; step "nightly start"

step cites
$PY -m robofig cites || echo "!! cites failed"

gpu_up() { curl -sf -m 3 "$GPU/health" >/dev/null; }

NEW=$($PY - <<'E'
import os
from robofig.common import load_venues, META
have = {f[:-6] for f in os.listdir(META / "papers")}
todo = [k for k in load_venues() if k not in have]
print(todo[0] if todo else "")
E
)
if [ -n "$NEW" ]; then
  step "crawl $NEW"
  if $PY -m robofig collect --keys "$NEW"; then
    for s in download extract thumbs topics; do
      step "$s $NEW"; $PY -m robofig $s --keys "$NEW" || echo "!! $s $NEW failed"
    done
  else
    echo "!! collect $NEW failed (ML venues need the 3090 for screening; retry tomorrow)"
  fi
else
  echo "   no new venue in config/venues.yaml"
fi

if gpu_up; then
  step tag;       $PY -m robofig tag --url $GPU --model qwen4-35b-a3b || echo "!! tag failed"
  step score;     $PY -m robofig score --url $GPU || echo "!! score failed"
  step translate; $PY -m robofig translate --url $GPU || echo "!! translate failed"
else
  echo "   3090 offline: skip tag / score / translate"
fi

step gallery
$PY -m robofig gallery || echo "!! gallery failed"
step "nightly done"
