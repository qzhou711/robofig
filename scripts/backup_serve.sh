#!/usr/bin/env bash
# 备份专用密钥的强制命令（写在 ~/.ssh/authorized_keys 里，这把密钥只能执行本脚本）：
#   1. 用 SQLite 在线备份接口给访问统计/投票库拍一份一致的快照（直接拷正在写的库可能拷到半截）
#   2. 交给 rrsync，只读、且只能访问 data/ 目录
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$ROOT/data/meta/snapshot"
"$ROOT/.venv/bin/python" - "$ROOT/data/meta/site.db" "$ROOT/data/meta/snapshot/site.db" <<'PY'
import sqlite3, sys
src, dst = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2] + ".tmp")
src.backup(dst); dst.close(); src.close()
import os; os.replace(sys.argv[2] + ".tmp", sys.argv[2])
PY
exec /usr/bin/rrsync -ro "$ROOT/data/"
