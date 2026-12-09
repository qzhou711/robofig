# 本地 GPU 节点（3090）+ 每日备份

在**你自己的 Linux 电脑**上运行，不是服务器上。本地电脑主动连服务器，家里路由器不用开放任何端口。

```
本地 llama-server 127.0.0.1:18080  <==SSH 反向隧道==  服务器 127.0.0.1:18080（只有服务器本机能访问）
本地 ~/robofig-backup/<日期>/       <==rsync 只读拉取==  服务器 data/（数据库先拍一致快照）
```

## 安装
```bash
git clone https://github.com/qzhou711/robofig.git && cd robofig/scripts/local
bash setup.sh                       # 编译 llama.cpp(CUDA)、下载约 37GB 模型（默认 Qwen4-35B-A3B，显存放不下的部分自动放内存）、生成两把专用密钥、装 systemd 用户服务
sudo loginctl enable-linger $USER   # 不登录也能开机自启
```
把 setup.sh 最后打印的两行公钥发给服务器管理员（Claude）。服务器会限制这两把密钥的权限：
- `robofig_tunnel`：只能在服务器的 127.0.0.1:18080 开一个转发端口，不能登录，也不能执行命令。
- `robofig_backup`：只能只读地 rsync 服务器的 `data/` 目录。

服务器登记好之后：
```bash
systemctl --user start robofig-tunnel.service robofig-backup.timer
systemctl --user start robofig-backup.service   # 立即备份一次
```

## 日常
- 状态：`systemctl --user status robofig-llm robofig-tunnel`，日志：`journalctl --user -u robofig-tunnel -f`
- 备份：每天 04:30 执行，保留 30 天，放在 `~/robofig-backup/`（`latest` 指向最新一份）。默认不含 PDF；要备份 PDF，运行 `WITH_PDFS=1 ~/robofig-local/backup.sh`。
- 显存不够（桌面程序占用较多）时：在 `~/.config/systemd/user/robofig-llm.service` 里把 `-c 16384 -np 2` 改成 `-c 8192 -np 1`，再执行 `systemctl --user daemon-reload && systemctl --user restart robofig-llm`。

## 服务器端会用到它的地方
- `scripts/run_tagging_gpu.sh`：用 3090 打标签；隧道断了会等它重连后续跑。
- 每周精选「重新生成候选」：3090 在线时自动看图写中英文点评初稿，不在线时退回模板。
