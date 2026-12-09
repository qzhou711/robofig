#!/usr/bin/env bash
# 浏览服务启停（公开浏览 + 投票，/admin/ 需密码；正式证书 fig.leanrobo.com）。
#   bash scripts/web.sh start|stop|restart       日志：logs/serve.log
# 防火墙已把 443 转到 8000，所以 https://fig.leanrobo.com 无需端口号。
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
DOMAIN=${ROBOFIG_DOMAIN:-fig.leanrobo.com}   # 换成你的域名，或设置环境变量 ROBOFIG_DOMAIN
PORT=8000
stop() {
  pid=$(ss -ltnp "sport = :$PORT" | grep -o 'pid=[0-9]*' | cut -d= -f2 | head -1)
  [ -n "$pid" ] && kill "$pid" && while kill -0 "$pid" 2>/dev/null; do sleep 0.2; done
  return 0
}
start() {
  setsid -f .venv/bin/python scripts/serve.py --public --domain "$DOMAIN" --port "$PORT" >> logs/serve.log 2>&1 < /dev/null
  for _ in $(seq 50); do ss -ltn "sport = :$PORT" | grep -q LISTEN && { echo "[web] started"; return 0; }; sleep 0.2; done
  echo "[web] failed to start, see logs/serve.log"; return 1
}
case "${1:-}" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  *) echo "usage: $0 start|stop|restart"; exit 1 ;;
esac
