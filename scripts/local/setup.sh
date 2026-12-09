#!/usr/bin/env bash
# 本地 3090 一键安装（在你自己的 Linux 电脑上运行，不是服务器上）：
#   编译 llama.cpp(CUDA) -> 下载 Qwen3-VL-30B-A3B -> 生成两把专用 SSH 密钥 -> 安装 systemd 用户服务
# 用法：bash setup.sh            （可重复执行，已完成的步骤会跳过）
set -euo pipefail
SERVER=${SERVER:-ubuntu@129.80.0.35}
BASE=${BASE:-$HOME/robofig-local}
HF=https://huggingface.co/Qwen/Qwen3-VL-30B-A3B-Instruct-GGUF/resolve/main
MODEL=Qwen3VL-30B-A3B-Instruct-Q4_K_M.gguf
MMPROJ=mmproj-Qwen3VL-30B-A3B-Instruct-Q8_0.gguf
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$BASE/models" "$HOME/.config/systemd/user"

echo "== 1/4 编译 llama.cpp（CUDA）"
command -v nvcc >/dev/null || echo "!! 没找到 nvcc：请确认 CUDA toolkit 在 PATH 里（如 /usr/local/cuda/bin）"
[ -d "$BASE/llama.cpp" ] || git clone --depth 1 https://github.com/ggml-org/llama.cpp "$BASE/llama.cpp"
cmake -S "$BASE/llama.cpp" -B "$BASE/llama.cpp/build" -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release >/dev/null
cmake --build "$BASE/llama.cpp/build" -j "$(nproc)" --target llama-server

echo "== 2/4 下载模型（约 19GB，断了重新执行会续传）"
for f in "$MODEL" "$MMPROJ"; do
  curl -fL -C - -o "$BASE/models/$f" "$HF/$f"
done

echo "== 3/4 生成专用 SSH 密钥（无密码，只用于隧道/备份，服务器端会限制它们的权限）"
for k in robofig_tunnel robofig_backup; do
  [ -f "$HOME/.ssh/$k" ] || ssh-keygen -q -t ed25519 -N "" -C "$k" -f "$HOME/.ssh/$k"
done

echo "== 4/4 安装 systemd 用户服务"
cp "$HERE/backup.sh" "$BASE/backup.sh"; chmod +x "$BASE/backup.sh"
for u in robofig-llm.service robofig-tunnel.service robofig-backup.service robofig-backup.timer; do
  sed -e "s#@BASE@#$BASE#g" -e "s#@SERVER@#$SERVER#g" -e "s#@MODEL@#$MODEL#g" -e "s#@MMPROJ@#$MMPROJ#g" \
    "$HERE/$u" > "$HOME/.config/systemd/user/$u"
done
systemctl --user daemon-reload
systemctl --user enable --now robofig-llm.service
systemctl --user enable robofig-tunnel.service robofig-backup.timer

cat <<MSG

完成。还差三步：
 1) 让服务在你没登录时也运行（开机自启）：  sudo loginctl enable-linger $USER
 2) 把下面两行公钥发给 Claude，由它登记到服务器（带权限限制）：
$(cat "$HOME/.ssh/robofig_tunnel.pub")
$(cat "$HOME/.ssh/robofig_backup.pub")
 3) 服务器登记好之后：
      systemctl --user start robofig-tunnel.service robofig-backup.timer
      systemctl --user start robofig-backup.service     # 立刻备份一次（第一次约 600MB）
查看状态：systemctl --user status robofig-llm robofig-tunnel   日志：journalctl --user -u robofig-tunnel -f
本地测试模型：curl http://127.0.0.1:18080/health
MSG
