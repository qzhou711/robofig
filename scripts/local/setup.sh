#!/usr/bin/env bash
# 本地 3090 一键安装（在你自己的 Linux 电脑上运行，不是服务器上）：
#   编译 llama.cpp(CUDA) -> 下载模型 -> 生成两把专用 SSH 密钥 -> 安装 systemd 用户服务
# 用法：bash setup.sh            （可重复执行：已下载完的文件跳过，下到一半的续传）
#
# 默认模型 Qwen4-35B-A3B（2026-12，MoE，每个 token 只算 3B 参数）UD-Q4_K_XL：
#   主体约 24.7GB + n-gram 词表(engram) 11.5GB + 视觉 0.9GB，共约 37GB。
#   3090 的 24GB 显存放不下全部：llama.cpp 的 --fit（默认开启）会自动把一部分专家层放到内存；
#   engram 每个 token 只查几行，指定放内存（-ot per_layer_token_embd=CPU）。需要内存约 20GB 以上。
# 换成 Qwen3.8-27B（普通模型，完全放进显存）：
#   HF_REPO=unsloth/Qwen3.8-27B-GGUF FILES="Qwen3.8-27B-UD-Q4_K_M.gguf mmproj-F16.gguf" \
#   EXTRA="--reasoning off" bash setup.sh
set -euo pipefail
SERVER=${SERVER:-ubuntu@129.80.0.35}
BASE=${BASE:-$HOME/robofig-local}
HF_REPO=${HF_REPO:-unsloth/Qwen4-35B-A3B-GGUF}
# 第一个文件是传给 -m 的模型（分片模型给第 1 片，其余分片放同一目录会自动加载），mmproj 开头的是视觉部分
FILES=${FILES:-"UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf mmproj-BF16.gguf"}
EXTRA=${EXTRA:-"--reasoning off -ot per_layer_token_embd=CPU"}
NAME=$(basename "$HF_REPO" -GGUF)          # 每个模型一个子目录：models/Qwen4-35B-A3B/
MDIR=$BASE/models/$NAME
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$BASE/models" "$HOME/.config/systemd/user"

echo "== 1/4 编译 llama.cpp（CUDA，更新到最新版：Qwen4 需要很新的版本）"
command -v nvcc >/dev/null || echo "!! 没找到 nvcc：请确认 CUDA toolkit 在 PATH 里（如 /usr/local/cuda/bin）"
if [ -d "$BASE/llama.cpp" ]; then git -C "$BASE/llama.cpp" pull --ff-only; else git clone --depth 1 https://github.com/ggml-org/llama.cpp "$BASE/llama.cpp"; fi
cmake -S "$BASE/llama.cpp" -B "$BASE/llama.cpp/build" -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release >/dev/null
cmake --build "$BASE/llama.cpp/build" -j "$(nproc)" --target llama-server

echo "== 2/4 下载模型 $HF_REPO 到 $MDIR（断了重新执行会续传）"
mkdir -p "$MDIR"
MODEL="" MMPROJ=""
for f in $FILES; do
  out="$MDIR/$(basename "$f")"
  url="https://huggingface.co/$HF_REPO/resolve/main/$f"
  want=$(curl -sIL "$url" | tr -d '\r' | awk 'tolower($1)=="content-length:"{n=$2} END{print n}')
  if [ -f "$out" ] && [ "$(stat -c %s "$out")" = "$want" ]; then echo "已下载：$(basename "$f")"
  else curl -fL -C - -o "$out" "$url"; fi
  case "$(basename "$f")" in mmproj*) MMPROJ=$out ;; *) [ -n "$MODEL" ] || MODEL=$out ;; esac
done

echo "== 3/4 生成专用 SSH 密钥（无密码，只用于隧道/备份，服务器端会限制它们的权限）"
for k in robofig_tunnel robofig_backup; do
  [ -f "$HOME/.ssh/$k" ] || ssh-keygen -q -t ed25519 -N "" -C "$k" -f "$HOME/.ssh/$k"
done

echo "== 4/4 安装 systemd 用户服务"
cp "$HERE/backup.sh" "$BASE/backup.sh"; chmod +x "$BASE/backup.sh"
for u in robofig-llm.service robofig-tunnel.service robofig-backup.service robofig-backup.timer; do
  sed -e "s#@BASE@#$BASE#g" -e "s#@SERVER@#$SERVER#g" -e "s#@MODEL@#$MODEL#g" -e "s#@MMPROJ@#$MMPROJ#g" -e "s#@EXTRA@#$EXTRA#g" \
    "$HERE/$u" > "$HOME/.config/systemd/user/$u"
done
systemctl --user daemon-reload
systemctl --user enable robofig-llm.service; systemctl --user restart robofig-llm.service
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
