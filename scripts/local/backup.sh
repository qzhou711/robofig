#!/usr/bin/env bash
# 从服务器拉取 data/ 的每日快照（本地主动拉取：服务器即使被入侵也删不掉这里的备份）。
# 每天一个目录，没变化的文件用硬链接共享，不重复占空间；保留最近 KEEP 天。
# 默认不含 15GB 的 PDF（可重新下载）；要备份 PDF：WITH_PDFS=1 backup.sh
set -euo pipefail
SERVER=${SERVER:-ubuntu@129.80.0.35}
DEST=${DEST:-$(xdg-user-dir DOCUMENTS 2>/dev/null || echo "$HOME/Documents")/robofig-backup}   # 默认放在「文档」目录下
KEEP=${KEEP:-30}
TODAY=$(date +%F)
mkdir -p "$DEST"
EXCL=(--exclude '/meta/site.db*')        # 正在写的数据库不直接拷，用服务器拍好的 meta/snapshot/site.db
[ "${WITH_PDFS:-0}" = 1 ] || EXCL+=(--exclude '/pdfs/')
LINK=(); [ -d "$DEST/latest" ] && LINK=(--link-dest "$DEST/latest/")
rsync -a --partial "${EXCL[@]}" "${LINK[@]}" \
  -e "ssh -i $HOME/.ssh/robofig_backup -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new" \
  "$SERVER:./" "$DEST/$TODAY.part/"
rm -rf "$DEST/$TODAY"; mv "$DEST/$TODAY.part" "$DEST/$TODAY"
ln -sfn "$TODAY" "$DEST/latest"
ls -1d "$DEST"/20??-??-?? | head -n -"$KEEP" | xargs -r rm -rf
echo "[backup] $TODAY ok: $(du -sh "$DEST/$TODAY" | cut -f1)"
