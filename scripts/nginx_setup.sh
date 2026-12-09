#!/usr/bin/env bash
# 安装 / 更新 Nginx 配置（需要 sudo）。改完 config/nginx/*.conf 后重新执行即可。
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
command -v nginx >/dev/null || sudo apt-get install -y nginx acl
sudo rm -f /etc/nginx/sites-enabled/default          # 不用默认站点（它会监听 80 端口）
# Nginx 工作进程（www-data）只需要能穿过 /home/ubuntu 这一层目录（不能列出内容），其余目录本来就对所有人可读
sudo setfacl -m u:www-data:x /home/ubuntu
sudo install -m 644 "$ROOT/config/nginx/robofig.conf" /etc/nginx/conf.d/robofig.conf
sudo install -m 644 "$ROOT/config/nginx/robofig_proxy.conf" /etc/nginx/robofig_proxy.conf
sudo nginx -t
sudo systemctl enable --now nginx
sudo systemctl reload nginx
echo "[nginx] ok"
