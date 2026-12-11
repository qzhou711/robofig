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

# 选今晚要抓的会议：还没收集过的会议里，失败次数最少、最久没试过的那个。
# 失败（报错或 0 篇）记到 logs/nightly_venues.json；失败过的会议至少隔 7 天再试，
# 所以一个一直失败的会议（比如还没公开的 ICLR 2027）不会挡住后面的会议。
STATE=logs/nightly_venues.json
NEW=$($PY - "$STATE" <<'E2'
import json, os, sys, time
from robofig.common import load_venues, META
st = json.load(open(sys.argv[1])) if os.path.exists(sys.argv[1]) else {}
have = {f[:-6] for f in os.listdir(META / "papers")
        if os.path.getsize(META / "papers" / f) > 0}
now = time.time()
todo = [(st.get(k, {}).get("fails", 0), i, k) for i, k in enumerate(load_venues())
        if k not in have and now - st.get(k, {}).get("last", 0) > 7 * 86400]
print(min(todo)[2] if todo else "")
E2
)
mark() {  # mark <venue> ok|fail
  $PY - "$STATE" "$1" "$2" <<'E2'
import json, os, sys, time
p, k, r = sys.argv[1:]
st = json.load(open(p)) if os.path.exists(p) else {}
if r == "ok": st.pop(k, None)
else: st[k] = {"fails": st.get(k, {}).get("fails", 0) + 1, "last": time.time()}
json.dump(st, open(p, "w"), indent=1)
E2
}
if [ -n "$NEW" ]; then
  step "crawl $NEW"
  F=data/meta/papers/$NEW.jsonl
  if $PY -m robofig collect --keys "$NEW" && [ -s "$F" ]; then
    mark "$NEW" ok
    for s in download extract thumbs topics; do
      step "$s $NEW"; $PY -m robofig $s --keys "$NEW" || echo "!! $s $NEW failed"
    done
  else
    [ -e "$F" ] && [ ! -s "$F" ] && rm -f "$F"   # 0 篇不算收集完成
    mark "$NEW" fail
    echo "!! collect $NEW failed or found 0 papers; retry in 7 days, other venues go first"
  fi
else
  echo "   no new venue to crawl (all collected, or failed ones waiting 7 days)"
fi

if gpu_up; then
  step tag;       $PY -m robofig tag --url $GPU --model qwen4-35b-a3b || echo "!! tag failed"
  step score;     $PY -m robofig score --url $GPU || echo "!! score failed"
  step translate; $PY -m robofig translate --url $GPU || echo "!! translate failed"
  step summary;   $PY -m robofig summary --url $GPU || echo "!! summary failed"
else
  echo "   3090 offline: skip tag / score / translate / summary"
fi

step gallery
$PY -m robofig gallery || echo "!! gallery failed"
step "nightly done"
