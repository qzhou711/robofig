<p align="center"><a href="https://fig.leanrobo.com"><img src="docs/images/banner.jpg" alt="RoboFig — Learn from the best Figure 1s in robotics" width="100%"></a></p>

# RoboFig — Robotics Paper Figure Gallery

**Live site: https://fig.leanrobo.com** · [中文说明](README_zh.md)

RoboFig automatically extracts the **teaser figure (Figure 1)** from papers at top robotics and graphics venues and
turns them into a searchable, taggable gallery, so researchers can study what makes a first figure clear and
attractive. It can also serve as a reference pool for AI-assisted figure generation.

- **841 teaser figures** from CoRL 2024/2025, RSS 2025, SIGGRAPH 2025/2026 and SIGGRAPH Asia 2025/2026
- Filter by **research topic** (manipulation, humanoid, VLA, ⚡ efficiency, rendering…), **figure role**
  (teaser, pipeline, architecture, results…), **layout**, **visual elements** and **background**
- Per-figure description and **design takeaways** written by a local vision-language model
- Community **votes** (♥), shareable links, Chinese / English UI

> Figures are copyrighted by their authors / publishers. This repository contains **code only**: no PDFs and no
> figures. Authors who want a figure removed from the live site can [open an issue](../../issues).

## Screenshots

[![RoboFig gallery](docs/images/gallery.jpg)](https://fig.leanrobo.com)

| Figure detail with design takeaways | Mobile |
|---|---|
| ![detail](docs/images/detail.jpg) | ![mobile](docs/images/mobile.jpg) |

## How it works

```
venues.yaml ─► collect ─► download ─► extract ─► thumbs ─► gallery ─► site/index.html
               paper      PDFs        Figure 1    WebP      static      + scripts/serve.py
               lists      (or arXiv)  crop (PNG)  480/720/  page        (votes, stats)
                                                  1600px
                          topics (keyword rules on title + abstract) ─┐
                          tag (local VLM: role, layout, takeaways)  ──┴─► merged into gallery
```

| Step | Module | Output |
|---|---|---|
| 1. Paper lists | `robofig/collect.py` (PMLR, roboticsproceedings.org, Crossref) + `arxiv.py` (title matching) | `data/meta/papers/<venue>.jsonl` |
| 2. PDFs | `robofig/download.py` | `data/pdfs/<venue>/<id>.pdf` |
| 3. Figure 1 crop | `robofig/extract.py` (PyMuPDF) | `data/figures/<venue>/<id>.png` |
| 4. Thumbnails | `robofig/thumbs.py` (WebP 480 / 720 / 1600 px) | `data/thumbs/` |
| 5. Gallery | `robofig/gallery.py` + `robofig/templates/` | `site/index.html`, `site/about.html` |
| Topics | `robofig/topics.py` (transparent regex rules) | `data/meta/topics.jsonl` |
| Visual tags | `robofig/tag.py` (Qwen4-35B-A3B on a local RTX 3090 via llama.cpp + reverse SSH tunnel, JSON-schema constrained; Qwen3-VL-4B on CPU as fallback) | `data/meta/tags.jsonl` |
| Web server | `scripts/serve.py` (HTTPS, votes, visitor stats) + `robofig/sitedb.py` (SQLite) | `data/meta/site.db` |

### Figure extraction in short

1. Find a caption starting with `Figure 1:` / `Fig. 1.` in the first 4 pages.
2. Grow a region upward from the caption by clustering images and vector drawings (gap < 30 pt), stopping at body
   paragraphs; try below if nothing is above.
3. Small-font text is kept as in-figure labels; body text, title, authors, affiliations, emails and URLs trim the edges.
4. Clip to the text column (drops the arXiv side stamp); single-column captions clip to their column.
5. Render at 200 DPI.

About 96% of papers with a PDF yield a crop (841 / 877); `robofig/qa.py` builds contact sheets for manual checking.

## Quick start

```bash
git clone https://github.com/qzhou711/robofig.git && cd robofig
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

.venv/bin/python -m robofig all --keys corl2025 --limit 20   # collect → download → extract → thumbs → gallery
.venv/bin/python -m robofig topics                           # keyword topics
.venv/bin/python -m http.server 8000 --bind 127.0.0.1        # open http://127.0.0.1:8000/site/
```

Add a venue by editing `config/venues.yaml`; every step is resumable and skips finished work (`--force` to redo).

### Visual tagging with a local VLM (optional)

Build [llama.cpp](https://github.com/ggml-org/llama.cpp) and download `Qwen3-VL-4B-Instruct` GGUF + mmproj into
`~/models/qwen3-vl-4B/`, then:

```bash
setsid -f bash scripts/run_tagging.sh 4B > logs/tagging.log 2>&1 < /dev/null   # resumable, auto-restarts the server
```

On a 2-core ARM CPU this takes about 2 minutes per figure. The live tags come from Qwen4-35B-A3B on a local RTX 3090
(≈5 s per figure), reached through a restricted reverse SSH tunnel — see `scripts/local/README.md` and
`scripts/run_rerole_then_tag.sh` (`python -m robofig rerole` re-judges only the figure role). Model selection notes are in
`experiments/vlm_bench/NOTES.md`.

### Hosting the site

`scripts/serve.py` serves the gallery over HTTPS with voting (one vote per browser per figure, per-IP caps) and a
password-protected `/admin/` page with visitor and vote statistics. See [docs/deploy.md](docs/deploy.md).

## Roadmap

- [ ] Robotics papers from ICRA, IROS, ICLR, NeurIPS, CVPR
- [ ] "Similar figures" via CLIP embeddings
- [ ] Weekly top-voted picks
- [ ] Submit your own paper

Suggestions and paper requests are welcome in [issues](../../issues). If you find RoboFig useful, a ★ helps others find it.

## License

Code: [MIT](LICENSE). Figures shown on the live site remain the property of their authors / publishers and are not
part of this repository. IP geolocation on the live site uses [DB-IP](https://db-ip.com) Lite (CC BY 4.0).
