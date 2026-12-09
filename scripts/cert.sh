#!/usr/bin/env bash
# 用 Cloudflare DNS 验证申请 / 续期 Let's Encrypt 证书（无需 root、无需开放 80 端口）。
#   申请：bash scripts/cert.sh issue fig.leanrobo.com
#   续期：bash scripts/cert.sh renew          （crontab 每天跑一次；快到期才真正续期，续期后让 Nginx 重新加载证书）
# 令牌：~/.secrets/cloudflare.ini，内容 dns_cloudflare_api_token = ...（只给该域名的 DNS 编辑权限，chmod 600）
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
LE=~/.local/share/letsencrypt
COMMON=(--config-dir "$LE/config" --work-dir "$LE/work" --logs-dir "$LE/logs"
        --dns-cloudflare --dns-cloudflare-credentials ~/.secrets/cloudflare.ini
        --dns-cloudflare-propagation-seconds 30 --non-interactive)
RESTART="sudo systemctl reload nginx"
case "${1:-}" in
  issue)  certbot certonly "${COMMON[@]}" --agree-tos --register-unsafely-without-email -d "$2" ;;
  renew)  certbot renew "${COMMON[@]}" --deploy-hook "$RESTART" ;;
  *) echo "usage: $0 issue <domain> | renew"; exit 1 ;;
esac
