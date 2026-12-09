#!/usr/bin/env bash
# 临时允许 Claude（运行在 Oracle 服务器上）登录这台电脑，到期自动失效。
#   bash grant-claude.sh         授权 2 小时
#   bash grant-claude.sh 6       授权 6 小时
#   bash grant-claude.sh revoke  立即收回（删除公钥 + 断开临时通道）
#   bash grant-claude.sh status  查看当前是否授权中
# 原理：本机 ~/.ssh/authorized_keys 临时加入 Claude 的公钥（带 expiry-time 到期时间，且只接受从本机隧道进来的连接），
#       同时开一条临时反向隧道：服务器 127.0.0.1:2222 -> 本机 127.0.0.1:22，到时自动断开。
#       不授权时，服务器没有任何途径连到这台电脑。私钥只在服务器上。
set -euo pipefail
SERVER=${SERVER:-ubuntu@129.80.0.35}
TAG=claude@robofig-server
PUB="ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAiG8eQ+xQUjzv4WsarASCBdxh7WnQgJSZ7l8KJegN2k $TAG"
AK=$HOME/.ssh/authorized_keys
PIDF=$HOME/.cache/robofig-grant.pid

revoke() {
  [ -f "$AK" ] && sed -i "/$TAG\$/d" "$AK"
  if [ -f "$PIDF" ]; then kill "$(cat "$PIDF")" 2>/dev/null || true; rm -f "$PIDF"; fi
}
alive() { [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; }

case "${1:-2}" in
  revoke) revoke; echo "已收回：公钥已删除，临时通道已断开。"; exit 0 ;;
  status)
    if alive && grep -q "$TAG\$" "$AK" 2>/dev/null; then
      echo "授权中，到期时间：$(grep "$TAG\$" "$AK" | sed -E 's/.*expiry-time="([0-9]{8})([0-9]{2})([0-9]{2})".*/\1 \2:\3/')"
    else echo "未授权"; fi
    exit 0 ;;
  ''|*[!0-9]*) echo "用法：bash grant-claude.sh [小时数|revoke|status]"; exit 1 ;;
esac
H=${1:-2}
if ! ss -ltnH 2>/dev/null | awk '{print $4}' | grep -qE '(^|[:.])22$'; then
  cat <<MSG
本机没有运行 SSH 服务。安装并只监听本机（局域网和外网都连不到，只有隧道能进来）：
  sudo apt install -y openssh-server
  echo 'ListenAddress 127.0.0.1' | sudo tee /etc/ssh/sshd_config.d/10-localhost-only.conf
  sudo systemctl restart ssh
（如果你平时需要从局域网 ssh 到这台电脑，就不要加 ListenAddress 那一行。）
MSG
  exit 1
fi

revoke
mkdir -p "$HOME/.ssh" "$(dirname "$PIDF")"; chmod 700 "$HOME/.ssh"
EXP=$(date -d "+$H hours" +%Y%m%d%H%M)
echo "expiry-time=\"$EXP\",from=\"127.0.0.1,::1\" $PUB" >> "$AK"; chmod 600 "$AK"
setsid nohup timeout "${H}h" ssh -NT -i "$HOME/.ssh/robofig_tunnel" -o IdentitiesOnly=yes -o ExitOnForwardFailure=yes \
  -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -R 127.0.0.1:2222:127.0.0.1:22 "$SERVER" >/dev/null 2>&1 < /dev/null &
echo $! > "$PIDF"
sleep 3
alive || { revoke; echo "临时通道没连上（看看 robofig-tunnel 能否正常工作），已撤销授权。"; exit 1; }
echo "已授权 ${H} 小时（到 $(date -d "+$H hours" '+%m-%d %H:%M')）。本机用户名：$(whoami)"
echo "提前收回：bash $0 revoke"
