<p align="center"><a href="https://fig.leanrobo.com"><img src="docs/images/banner.jpg" alt="RoboFig — 机器人论文主图库" width="100%"></a></p>

# RoboFig · 机器人论文主图库

**在线浏览：https://fig.leanrobo.com** · [English](README.md)

从机器人与图形学顶会论文中自动抽取 **Figure 1（主图 / teaser）**，建成可检索、可筛选的参考库，
用来学习好的主图设计，也可作为 AI 生成主图（PaperBanana / AutoFigure 等）的参考图源。

- **841 张主图**：CoRL 2024/2025、RSS 2025、SIGGRAPH 2025/2026、SIGGRAPH Asia 2025/2026
- 按**研究主题**（操作、人形、VLA、⚡效率、渲染…）、**图的作用**（概念、Pipeline、网络结构、结果展示…）、**版式**、**视觉元素**、**底色**筛选
- 每张图有本地视觉模型写的描述与**设计要点**
- 投票（♥）、可分享链接、中英文切换

> 图片版权归原论文作者 / 出版方。本仓库**只包含代码**，不含 PDF 和图片。作者如需从网站移除图片，请[提 Issue](../../issues)。

## 截图

[![RoboFig 图库](docs/images/gallery.jpg)](https://fig.leanrobo.com)

| 详情页：描述与设计要点 | 手机端 |
|---|---|
| ![详情](docs/images/detail.jpg) | ![手机](docs/images/mobile.jpg) |

## 目录结构

```
robofig/
├── config/
│   ├── venues.yaml         # 要收录的会议（加新会议只改这里）
│   └── site.yaml           # 网站名、GitHub 地址、联系方式
├── robofig/                # 代码，每个步骤一个模块
│   ├── collect.py          # 1. 抓论文列表        -> data/meta/papers/<key>.jsonl
│   ├── arxiv.py            #    按标题匹配 arXiv（官方 PDF 不可用时）
│   ├── download.py         # 2. 下载 PDF          -> data/pdfs/<key>/<pid>.pdf
│   ├── extract.py          # 3. 抽取 Figure 1     -> data/figures/<key>/<pid>.png
│   ├── thumbs.py           # 4. 网页用 WebP 缩略图 -> data/thumbs/<key>/<pid>_{480,720,1600}.webp
│   ├── gallery.py          # 5. 生成网页          -> site/index.html、site/about.html
│   ├── templates/          #    网页模板（图库、关于）
│   ├── topics.py           #    文字主题标签      -> data/meta/topics.jsonl
│   ├── tag.py              #    看图标签（本地 VLM）-> data/meta/tags.jsonl
│   ├── sitedb.py           #    访客记录与投票    -> data/meta/site.db
│   ├── qa.py               #    质检缩略图        -> site/qa/<key>_<n>.jpg
│   └── common.py           #    路径与读写工具
├── scripts/                # 模型服务 / 打标签 / 网站（serve.py、web.sh）/ 证书 / IP 库更新
├── docs/deploy.md          # 部署说明
├── experiments/vlm_bench/  # 本地视觉模型选型测试与记录
├── data/  site/  logs/     # 生成物（不进 git）
```

## 用法

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m robofig all                      # 全流程：collect→download→extract→thumbs→gallery
.venv/bin/python -m robofig extract --keys corl2025 --force   # 只重抽某个会议
.venv/bin/python -m robofig topics                   # 文字主题标签（几秒）
.venv/bin/python -m robofig qa --keys rss2025        # 生成质检缩略图，并列出失败项
.venv/bin/python -m http.server 8000 --bind 127.0.0.1   # 本地浏览 http://127.0.0.1:8000/site/
```

所有步骤都可重复运行：已下载 / 已抽取的会跳过（`--force` 强制重抽）。

## 网站

```bash
bash scripts/web.sh restart          # 启动 / 重启（stop、start 同理）；日志 logs/serve.log
bash scripts/nginx_setup.sh          # 安装 / 更新 Nginx 配置（TLS、限流、拦截爬虫、防盗链）
bash scripts/cert.sh renew           # 证书续期（crontab 每天自动跑，续期后 Nginx 重新加载证书）
bash scripts/update_geoip.sh         # 更新 IP 地理位置库（DB-IP Lite，每月一次）
```

- Nginx 在前面做 TLS、按 IP 限流（页面每分钟 60 次；原图 / 大图另有每日上限）、拦截爬虫和 AI 抓取、防盗链；serve.py 只监听本机。
- 只开放 `site/`、`data/figures/`、`data/thumbs/`，PDF 和代码不对外；页面 gzip 压缩，图片浏览器缓存 7 天。
- 投票：同一浏览器每张图一票，再点取消；同一 IP 每张图最多 5 票、每天最多 300 票（兼顾共用 IP 的实验室与防刷）。
- 访客与投票统计：`/admin/`（需密码，见 `config/serve_auth.txt`，不进 git）；数据在 `data/meta/site.db`。
- 证书、443 端口、定时任务等见 [docs/deploy.md](docs/deploy.md)。

## 当前收录

| key | 来源 | 备注 |
|---|---|---|
| corl2024 / corl2025 | PMLR v270 / v305 | 官方 PDF |
| rss2025 | roboticsproceedings.org rss21 | 官方 PDF 是扫描版无文字层，改用 arXiv 版 |
| sig2025 / sig2026 | ACM TOG 44(4) / 45(4)，列表来自 Crossref | SIGGRAPH 期刊轨；PDF 来自 arXiv |
| siga2025 / siga2026 | ACM TOG 44(6) / 45(6)，列表来自 Crossref | SIGGRAPH Asia 期刊轨；同上 |

| 会议 | 论文 | 有 PDF | 抽图成功 | 未找到图注 | 图注上下无图形 |
|---|---|---|---|---|---|
| CoRL 2024 | 264 | 264 | 250 | 10 | 4 |
| CoRL 2025 | 263 | 263 | 251 | 10 | 2 |
| RSS 2025 | 163 | 144（arXiv 匹配） | 140 | 2 | 2 |
| SIGGRAPH 2025 | 132 | 56（arXiv） | 55 | 0 | 1 |
| SIGGRAPH Asia 2025 | 100 | 46（arXiv） | 44 | 2 | 0 |
| SIGGRAPH 2026 | 133 | 56（arXiv） | 55 | 0 | 1 |
| SIGGRAPH Asia 2026 | 98 | 48（arXiv） | 46 | 1 | 1 |
| **合计** | 1153 | 877 | **841** | | |

SIGGRAPH 只有约 44% 的论文在 arXiv 上。SIGGRAPH 会议轨（Conference Papers）暂未收录。
已知问题：极少数主图会带入论文标题或作者行；少数论文没有 `Figure 1` 图注，目前跳过；RSS 有 19 篇在 arXiv 上找不到。

## 标签

| 来源 | 内容 |
|---|---|
| `topics.py`（文字规则） | 研究主题，依据标题 + PDF 首页摘要 + 图注 |
| `tag.py`（本地视觉模型 Qwen3-VL-4B） | 图的作用、版式、视觉元素、底色、是否有效率数字、描述、设计要点 |

看图打标签需要 [llama.cpp](https://github.com/ggml-org/llama.cpp) 和 Qwen3-VL-4B（GGUF + mmproj，放在 `~/models/qwen3-vl-4B/`）。
2 核 CPU 约 2 分钟一张，后台运行、可断点续跑、模型服务崩溃会自动重启：

```bash
setsid -f bash scripts/run_tagging.sh 4B > logs/tagging.log 2>&1 < /dev/null   # 启动
tail -f logs/tagging.log                                                          # 看进度
pkill -f run_tagging.sh; pkill llama-server                                       # 停止（再启动会续跑）
.venv/bin/python -m robofig gallery                                               # 把已完成的标签更新进网页
```

模型选型与测试记录见 `experiments/vlm_bench/NOTES.md`。审美评分不由本地小模型做（测试无区分度）。

## 抽图规则（extract.py）

1. 前 4 页找以 `Figure 1:` / `Fig. 1.` 开头的图注；
2. 从图注向上聚类位图与矢量图形（间隙 < 30pt，遇正文段落停止），上方没有再试下方；
3. 字号小于正文的短文本视为图内标注并入；正文字号的文本、标题、作者、单位、邮箱、网址用于修边；
4. 横向限制在版心内（排除 arXiv 竖排水印与位图溢出），图注在单栏时限制在本栏；
5. 按图注边缘裁切，200 DPI 渲染。

## 许可

代码：[MIT](LICENSE)。网站上展示的图片版权归原作者 / 出版方，不属于本仓库。IP 地理位置使用 [DB-IP](https://db-ip.com) Lite（CC BY 4.0）。
