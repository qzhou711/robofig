#!/usr/bin/env bash
# 更新 IP 地理位置库（DB-IP City Lite，CC BY 4.0，每月发布）-> data/geoip/dbip-city-lite.mmdb，然后重启浏览服务。
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DIR="$ROOT/data/geoip"; mkdir -p "$DIR"
M=$(date -u +%Y-%m)
curl -sfL -o "$DIR/new.mmdb.gz" "https://download.db-ip.com/free/dbip-city-lite-$M.mmdb.gz"
gunzip -f "$DIR/new.mmdb.gz"
mv "$DIR/new.mmdb" "$DIR/dbip-city-lite.mmdb"
bash "$ROOT/scripts/web.sh" restart
echo "[geoip] updated to $M"
