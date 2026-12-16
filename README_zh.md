<p align="center"><a href="https://fig.leanrobo.com"><img src="docs/images/banner.jpg" alt="RoboFig — 机器人论文主图库" width="100%"></a></p>

<p align="center">
  <a href="https://fig.leanrobo.com/site/?ref=badge"><img src="https://fig.leanrobo.com/site/badge.svg" alt="Featured on RoboFig"></a>
  <a href="https://fig.leanrobo.com"><img src="https://img.shields.io/badge/live-fig.leanrobo.com-2f5bd3" alt="Live site"></a>
  <a href="https://github.com/qzhou711/robofig/stargazers"><img src="https://img.shields.io/github/stars/qzhou711/robofig?style=flat&logo=github&color=f5c518" alt="GitHub stars"></a>
  <img src="https://img.shields.io/badge/%E4%B8%BB%E5%9B%BE-4476-e8590c" alt="Figures">
  <a href="docs/dataset.md"><img src="https://img.shields.io/badge/%E6%95%B0%E6%8D%AE%E9%9B%86-CC%20BY%204.0-0a7d8c" alt="Dataset CC BY 4.0"></a>
  <img src="https://img.shields.io/badge/LLM-Qwen4--35B--A3B%20(local)-7b3fe4" alt="Local LLM">
  <img src="https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <a href="https://github.com/qzhou711/robofig/commits"><img src="https://img.shields.io/github/last-commit/qzhou711/robofig?color=555" alt="Last commit"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2b9348" alt="MIT"></a>
</p>

# RoboFig · 机器人论文主图库

**在线浏览：https://fig.leanrobo.com** · [English](README.md)

从机器人与具身智能论文中自动抽取 **Figure 1（主图 / teaser）**，建成可检索、可筛选的参考库，
用来学习好的主图设计，也可作为 AI 生成主图（PaperBanana / AutoFigure 等）的参考图源。

- **4476 张主图**：CoRL、RSS、SIGGRAPH / SIGGRAPH Asia，CVPR、ICCV、ICLR、ICML、NeurIPS 中的机器人与具身智能论文，以及 2026 年被引最多的机器人论文
- **排序**：引用最多、年均引用最多、设计推荐、按会议、票数最多
- **筛选**：研究主题（操作、人形、VLA、世界模型、⚡效率…）、图的作用（概念、Pipeline、网络结构、结果展示…）、版式、视觉元素、底色
- 每张图有本地视觉模型写的描述、**设计要点**和**六维设计评分**；引用数来自 [OpenAlex](https://openalex.org)
- **公开元数据**：全部标签、评分、引用数可作为[数据集下载](docs/dataset.md)（CC BY 4.0，不含图片）
- **每周精选**、收藏（☆）、投票（♥）、可分享链接、中英文切换（按访客所在地区自动选默认语言）

> 图片版权归原论文作者 / 出版方。本仓库**只包含代码**，不含 PDF 和图片。作者如需从网站移除图片，请[提 Issue](../../issues)。

## 截图

[![RoboFig 图库（按引用排序）](docs/images/gallery.jpg)](https://fig.leanrobo.com)

| 详情页：标签、设计评分、设计要点 | 手机端：图库、详情、关于 |
|---|---|
| ![详情](docs/images/detail.jpg) | ![手机](docs/images/mobile.jpg) |

## 当前收录

| 会议 | 年份 | 张数 | 论文列表来源 |
|---|---|---|---|
| CoRL | 2019–2025 | 1316 | PMLR |
| RSS | 2021–2025 | 534 | roboticsproceedings.org（官方 PDF 多为扫描版，改用 arXiv 版） |
| SIGGRAPH / SIGGRAPH Asia | 2025–2026 | 202 | Crossref，ACM TOG 期刊轨（PDF 来自 arXiv） |
| CVPR、ICCV、ICLR、ICML、NeurIPS | 2025–2026 | 2261 | Hugging Face `ai-conferences/*`，只收机器人相关论文（见下） |
| 2026 年被引最多的机器人论文 | 2026 | 163 | OpenAlex 按引用数取前 200，用 arXiv 版 |

**ML / CV 会议里怎么判断是机器人论文**：先用宽松的关键词在标题 + 摘要里粗筛（robot、manipulation、embodied、humanoid、
VLA、world model、autonomous driving、navigation、drone、sim-to-real…），再由本地大模型复核，原则是"宁滥勿缺、拿不准就收"：
机器人、机器人学习、具身智能、世界模型、自动驾驶、为行动服务的感知都算。已在其他会议收录过的论文按 arXiv 编号和标准化标题去重。

抽图成功率约 95%（4476 / 4716），其余是找不到 `Figure 1` 图注，或图注旁没有图形。SIGGRAPH 只有约 44% 的论文在 arXiv 上，会议轨暂未收录。

## 目录结构

```
robofig/
├── config/
│   ├── venues.yaml         # 要收录的会议（加新会议只改这里）
│   └── site.yaml           # 网站名、GitHub 地址、联系方式
├── robofig/                # 代码，每个步骤一个模块
│   ├── collect.py          # 1. 抓论文列表（含 ML 会议的机器人筛选）-> data/meta/papers/<key>.jsonl
│   ├── arxiv.py            #    按标题匹配 arXiv（官方 PDF 不可用时）
│   ├── download.py         # 2. 下载 PDF          -> data/pdfs/<key>/<pid>.pdf
│   ├── extract.py          # 3. 抽取 Figure 1     -> data/figures/<key>/<pid>.png
│   ├── thumbs.py           # 4. 网页用 WebP 缩略图 -> data/thumbs/<key>/<pid>_{480,720,1600}.webp
│   ├── gallery.py          # 5. 生成网页          -> site/index.html、about.html、picks.html
│   ├── templates/          #    网页模板（图库、关于、每周精选）
│   ├── topics.py           #    文字主题标签      -> data/meta/topics.jsonl
│   ├── tag.py              #    看图标签（视觉模型）-> data/meta/tags.jsonl
│   ├── score.py            #    六维设计评分      -> data/meta/scores.jsonl
│   ├── translate.py        #    描述与设计要点翻成中文 -> data/meta/tags_zh.jsonl
│   ├── cites.py            #    引用数（OpenAlex） -> data/meta/cites.json
│   ├── summary.py          #    三句话读懂论文（问题 / 方法 / 结果，中英）-> summaries.jsonl
│   ├── export.py           #    导出公开元数据数据集（不含图片）-> data/export/
│   ├── picks.py            #    每周精选（AI 初选 → 管理员审核） -> data/picks/
│   ├── sitedb.py           #    访客记录、投票、IP 地区 -> data/meta/site.db
│   ├── qa.py               #    质检缩略图        -> site/qa/<key>_<n>.jpg
│   └── common.py           #    路径与读写工具
├── scripts/                # 网站（serve.py、web.sh）/ 每晚任务（nightly.sh）/ 打标签 / 证书 / IP 库更新
│   └── local/              #    3090 端：模型服务、反向隧道、每日备份
├── docs/deploy.md          # 部署说明
├── experiments/            # 视觉模型选型、评分校准等实验记录
├── data/  site/  logs/     # 生成物（不进 git）
```

## 用法

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m robofig all --keys corl2025      # 全流程：collect→download→extract→thumbs→gallery
.venv/bin/python -m robofig extract --keys corl2025 --force   # 只重抽某个会议
.venv/bin/python -m robofig topics                   # 文字主题标签（几秒）
.venv/bin/python -m robofig qa --keys rss2025        # 生成质检缩略图，并列出失败项
.venv/bin/python -m http.server 8000 --bind 127.0.0.1   # 本地浏览 http://127.0.0.1:8000/site/
```

所有步骤都可重复运行：已完成的会跳过（`--force` 强制重做）。

### 视觉模型（打标签、评分、翻译）

需要一个 OpenAI 兼容的模型服务（如 [llama.cpp](https://github.com/ggml-org/llama.cpp) 的 `llama-server`）：

```bash
.venv/bin/python -m robofig tag       --url http://127.0.0.1:8080 --model <模型名>
.venv/bin/python -m robofig score     --url http://127.0.0.1:8080
.venv/bin/python -m robofig translate --url http://127.0.0.1:8080
.venv/bin/python -m robofig cites     # OpenAlex key 可放在 ~/.secrets/openalex*.key（可多个，额度用完自动换下一个）
```

线上的标签、评分和翻译由本地 RTX 3090 上的 **Qwen4-35B-A3B** 完成（约 5 秒一张），服务器通过受限的反向 SSH 隧道访问，
配置见 `scripts/local/`。没有 GPU 时可用 CPU 跑 Qwen3-VL-4B（2 核约 2 分钟一张，`scripts/run_tagging.sh`）。
选型记录见 `experiments/vlm_bench/NOTES.md`。

**设计评分**：按视觉内容、信息清晰度、视觉层次、制作精度、可读性、吸引力六个维度各打 1–5 分，总分 0–100，视觉内容和吸引力权重最高。
默认的"设计推荐"排序 = 图中真实图像的种类 60% + 模型评分 40%，权重按人工两两比较的结果校准。

### 每晚任务

`scripts/nightly.sh`（crontab，北京时间 02:00）：在 OpenAlex 每日额度内补充 / 刷新引用数；每晚最多抓一个 `venues.yaml` 里新加的会议；
3090 隧道在线时给新图打标签、评分、翻译；最后重新生成网站。抓取失败或抓到 0 篇（例如会议论文还没公开）的会议 7 天后再试，不会挡住后面的会议。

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
- 默认语言：中国大陆 / 港澳台访客默认中文，其他地区默认英文；手动切换后以用户选择为准。
- GitHub Star 数由服务器统一获取并缓存 5 分钟（`/api/stars`），国内访客也能正常显示。
- 访客与投票统计、每周精选审核：`/admin/`（需密码，见 `config/serve_auth.txt`，不进 git）；数据在 `data/meta/site.db`。
- 证书、443 端口、定时任务等见 [docs/deploy.md](docs/deploy.md)。

## 抽图规则（extract.py）

1. 前 6 页找以 `Figure 1:` / `Fig. 1.` 开头的图注，包括和正文合并在一个文本块里的图注；
2. 从图注向上聚类位图与矢量图形（间隙 < 30pt，遇正文段落停止），上方没有再试下方；
3. 字号小于正文的短文本视为图内标注并入；正文字号的文本、标题、作者、单位、邮箱、网址用于修边；
4. 横向限制在版心内（排除 arXiv 竖排水印与位图溢出），图注在单栏时限制在本栏；
5. 按图注边缘裁切，200 DPI 渲染。

## 计划

- [x] ICLR、NeurIPS、CVPR、ICCV、ICML 中的机器人论文
- [x] 每周精选
- [ ] ICRA / IROS
- [ ] 基于图像向量的"相似主图"
- [ ] 作者自助提交论文

**你的论文被收录了吗？** 在网站上打开对应的图，点 **作者徽章** 即可复制
[![Featured on RoboFig](https://fig.leanrobo.com/site/badge.svg)](https://fig.leanrobo.com/site/?ref=badge) 徽章，放进项目主页或 README。

欢迎在 [Issues](../../issues) 推荐论文或提建议。觉得有用的话，点个 ★ 能让更多人看到。

## 许可

代码：[MIT](LICENSE)。网站上展示的图片版权归原作者 / 出版方，不属于本仓库。引用数来自 [OpenAlex](https://openalex.org)（CC0）。IP 地理位置使用 [DB-IP](https://db-ip.com) Lite（CC BY 4.0）。
