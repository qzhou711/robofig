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
- 备份：每天 04:30 执行，保留 30 天，放在 `~/Documents/robofig-backup/`（系统的「文档」目录）（`latest` 指向最新一份）。默认不含 PDF；要备份 PDF，运行 `WITH_PDFS=1 ~/robofig-local/backup.sh`。
- 显存不够（桌面程序占用较多）时：在 `~/.config/systemd/user/robofig-llm.service` 里把 `-c 16384 -np 2` 改成 `-c 8192 -np 1`，再执行 `systemctl --user daemon-reload && systemctl --user restart robofig-llm`。

## 服务器端会用到它的地方
- `scripts/run_tagging_gpu.sh`：用 3090 打标签；隧道断了会等它重连后续跑。
- 每周精选「重新生成候选」：3090 在线时自动看图写中英文点评初稿，不在线时退回模板。

## 服务器端登记方式（`~/.ssh/authorized_keys`，供以后重装参考）
```
restrict,port-forwarding,permitlisten="127.0.0.1:18080",permitopen="127.0.0.1:1",command="/bin/false" ssh-ed25519 <robofig_tunnel 公钥>
restrict,command="/home/ubuntu/research/robofig/scripts/backup_serve.sh" ssh-ed25519 <robofig_backup 公钥>
```
- 隧道密钥：只能在服务器的 127.0.0.1:18080 开反向转发。`permitopen` 指向一个没有程序监听的端口，等于禁止正向转发（`-L`）。不能登录，也不能执行命令。
- 备份密钥：只能运行 `backup_serve.sh`，先拍数据库快照，再交给 rrsync 只读访问 `data/`；`..` 越界和写入都会被拒绝。
- 另需安装 rsync（服务器自带 rrsync），并在 `/etc/ssh/sshd_config.d/50-robofig-keepalive.conf` 写入 `ClientAliveInterval 30` 和 `ClientAliveCountMax 3`，让异常断开的隧道约 90 秒内释放端口。

## 临时授权 Claude 登录这台电脑（`grant-claude.sh`）
平时服务器连不到这台电脑。需要 Claude 帮你在本地操作时：
```bash
bash grant-claude.sh        # 授权 2 小时（也可以写小时数，如 bash grant-claude.sh 6）
bash grant-claude.sh status # 查看是否授权中、几点到期
bash grant-claude.sh revoke # 立即收回
```
- 授权时做两件事：在本机 `authorized_keys` 里加入 Claude 的公钥（带 `expiry-time` 到期时间，且只接受从隧道进来的连接），再开一条到点自动断开的临时隧道，把服务器的 127.0.0.1:2222 转到本机的 127.0.0.1:22。
- 到期后公钥自动失效，隧道也会断开；收回时公钥会被删除。
- 私钥只在服务器上（`~/.ssh/robofig_to_local`）。在授权期间，服务器如果被入侵，攻击者也能登录这台电脑，所以授权时间尽量短，用完就收回。
- 需要本机运行 SSH 服务。如果没有，脚本会提示安装方法，建议设成只监听本机（`ListenAddress 127.0.0.1`）。
