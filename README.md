<p align="center"><a href="https://fig.leanrobo.com"><img src="docs/images/banner.jpg" alt="RoboFig — Learn from the best Figure 1s in robotics" width="100%"></a></p>

<p align="center">
  <a href="https://fig.leanrobo.com/site/?ref=badge"><img src="https://fig.leanrobo.com/site/badge.svg" alt="Featured on RoboFig"></a>
  <a href="https://fig.leanrobo.com"><img src="https://img.shields.io/badge/live-fig.leanrobo.com-2f5bd3" alt="Live site"></a>
  <a href="https://github.com/qzhou711/robofig/stargazers"><img src="https://img.shields.io/github/stars/qzhou711/robofig?style=flat&logo=github&color=f5c518" alt="GitHub stars"></a>
  <img src="https://img.shields.io/badge/figures-4%2C476-e8590c" alt="Figures">
  <a href="docs/dataset.md"><img src="https://img.shields.io/badge/dataset-CC%20BY%204.0-0a7d8c" alt="Dataset CC BY 4.0"></a>
  <img src="https://img.shields.io/badge/LLM-Qwen4--35B--A3B%20(local)-7b3fe4" alt="Local LLM">
  <img src="https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <a href="https://github.com/qzhou711/robofig/commits"><img src="https://img.shields.io/github/last-commit/qzhou711/robofig?color=555" alt="Last commit"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2b9348" alt="MIT"></a>
</p>

# RoboFig — Robotics Paper Figure Gallery

**Live site: https://fig.leanrobo.com** · [中文说明](README_zh.md)

RoboFig automatically extracts the **teaser figure (Figure 1)** from robotics and embodied-AI papers and turns them
into a searchable gallery, so researchers can see what makes a first figure clear and attractive. It can also serve
as a reference pool for AI-assisted figure generation.

- **4,476 teaser figures** from CoRL, RSS, SIGGRAPH / SIGGRAPH Asia, robotics & embodied-AI papers from CVPR, ICCV,
  ICLR, ICML and NeurIPS, plus the most-cited robotics papers of 2026
- **Sort** by citations (total or per year), design score, venue or community votes
- **Filter** by research topic (manipulation, humanoid, VLA, world models, ⚡ efficiency…), figure role (teaser,
  pipeline, architecture, results…), layout, visual elements and background
- Per figure: a description, **design takeaways** and a **six-dimension design score**, written by a local
  vision-language model; citation counts from [OpenAlex](https://openalex.org)
- **Open metadata**: all tags, scores and citation counts as a [downloadable dataset](docs/dataset.md) (CC BY 4.0, no images)
- **Weekly picks**, bookmarks (☆), votes (♥), shareable links, Chinese / English UI (default chosen by visitor region)

> Figures are copyrighted by their authors / publishers. This repository contains **code only**: no PDFs and no
> figures. Authors who want a figure removed from the live site can [open an issue](../../issues).

## Screenshots

[![RoboFig gallery, sorted by citations](docs/images/gallery.jpg)](https://fig.leanrobo.com)

| Figure detail: tags, design score, takeaways | Mobile: gallery, detail, about |
|---|---|
| ![detail](docs/images/detail.jpg) | ![mobile](docs/images/mobile.jpg) |

## Coverage

| Venue | Years | Figures | Paper list from |
|---|---|---|---|
| CoRL | 2019–2025 | 1,316 | PMLR |
| RSS | 2021–2025 | 534 | roboticsproceedings.org (PDFs via arXiv) |
| SIGGRAPH / SIGGRAPH Asia | 2025–2026 | 202 | Crossref, ACM TOG journal track (PDFs via arXiv) |
| CVPR, ICCV, ICLR, ICML, NeurIPS | 2025–2026 | 2,261 | Hugging Face `ai-conferences/*`, robotics papers only (see below) |
| Most-cited robotics papers of 2026 | 2026 | 163 | OpenAlex, top 200 by citations, arXiv versions |

**Which ML / CV papers count as robotics.** A broad keyword filter on title + abstract (robot, manipulation,
embodied, humanoid, VLA, world model, autonomous driving, navigation, drones, sim-to-real…) followed by a local LLM
check whose rule is *"when in doubt, include"*: robots, robot learning, embodied AI, world models, autonomous
driving and perception meant for acting all count. Papers already collected under another venue are de-duplicated
by arXiv id and normalized title.

## How it works

```
venues.yaml ─► collect ─► download ─► extract ─► thumbs ───────────► gallery ─► site/
               paper      PDFs        Figure 1    WebP 480/720/1600   static     + scripts/serve.py
               lists      (or arXiv)  crop (PNG)                      pages      (votes, stats, stars)
                 │
                 └─ screen (LLM, ML/CV venues)

    topics (keyword rules) · tag (VLM: role, layout, takeaways) · score (VLM rubric)
    · translate (zh) · cites (OpenAlex)  ──────────────────────────► merged into gallery
```

| Step | Module | Output |
|---|---|---|
| Paper lists | `robofig/collect.py` (PMLR, RSS, Crossref, Hugging Face, OpenAlex) + `arxiv.py` | `data/meta/papers/<venue>.jsonl` |
| PDFs | `robofig/download.py` | `data/pdfs/<venue>/<id>.pdf` |
| Figure 1 crop | `robofig/extract.py` (PyMuPDF) | `data/figures/<venue>/<id>.png` |
| Thumbnails | `robofig/thumbs.py` | `data/thumbs/` |
| Topics | `robofig/topics.py` (transparent regex rules) | `data/meta/topics.jsonl` |
| Visual tags | `robofig/tag.py` (JSON-schema constrained VLM) | `data/meta/tags.jsonl` |
| Design score | `robofig/score.py` (rubric, weights calibrated on human pairwise picks) | `data/meta/scores.jsonl` |
| Chinese text | `robofig/translate.py` | `data/meta/tags_zh.jsonl` |
| Citations | `robofig/cites.py` (OpenAlex: DOI batches, then title search) | `data/meta/cites.json` |
| Paper in 3 sentences (problem / idea / result, EN + ZH) | `robofig/summary.py` (Qwen on the 3090, from abstract + intro) | `data/meta/summaries.jsonl` |
| Metadata export | `robofig/export.py` (no images; see [docs/dataset.md](docs/dataset.md)) | `data/export/` |
| Weekly picks | `robofig/picks.py` (AI shortlist → admin review at `/admin/picks`) | `data/picks/` |
| Gallery | `robofig/gallery.py` + `robofig/templates/` | `site/index.html`, `about.html`, `picks.html` |
| Web server | `scripts/serve.py` + `robofig/sitedb.py` (SQLite) | `data/meta/site.db` |

The live tags, scores and translations come from **Qwen4-35B-A3B** running on a local RTX 3090 (llama.cpp), reached
from the server through a restricted reverse SSH tunnel (`scripts/local/`). Qwen3-VL-4B on CPU works as a slow
fallback. Model selection notes: `experiments/vlm_bench/NOTES.md`.

### Figure extraction in short

1. Find a caption starting with `Figure 1:` / `Fig. 1.` in the first 6 pages, including captions merged into a
   larger text block.
2. Grow a region from the caption by clustering images and vector drawings (gap < 30 pt), stopping at body
   paragraphs; try below if nothing is above.
3. Small-font text is kept as in-figure labels; body text, title, authors, affiliations, emails and URLs trim the edges.
4. Clip to the text column (drops the arXiv side stamp); single-column captions clip to their column.
5. Render at 200 DPI.

95% of papers with a PDF yield a crop (4,476 / 4,716; the rest have no `Figure 1` caption or no graphics next to it).
`python -m robofig qa` builds contact sheets for manual checking.

### Design score

Each figure is rated 1–5 on visual substance, message clarity, visual hierarchy, craft, readability and appeal; the
total (0–100) weights substance and appeal highest. The default **Design picks** sort combines the variety of real
imagery in the figure (60%) with the model rating (40%); these weights were calibrated against human pairwise choices.

## Quick start

```bash
git clone https://github.com/qzhou711/robofig.git && cd robofig
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

.venv/bin/python -m robofig all --keys corl2025 --limit 20   # collect → download → extract → thumbs → gallery
.venv/bin/python -m robofig topics                           # keyword topics
.venv/bin/python -m http.server 8000 --bind 127.0.0.1        # open http://127.0.0.1:8000/site/
```

Add a venue by editing `config/venues.yaml`. Every step is resumable and skips finished work (`--force` to redo).

With an OpenAI-compatible VLM endpoint (e.g. llama.cpp `llama-server`):

```bash
.venv/bin/python -m robofig tag       --url http://127.0.0.1:8080 --model <name>
.venv/bin/python -m robofig score     --url http://127.0.0.1:8080
.venv/bin/python -m robofig translate --url http://127.0.0.1:8080
.venv/bin/python -m robofig cites     # optional OpenAlex key(s) in ~/.secrets/openalex*.key
```

### Nightly job

`scripts/nightly.sh` (cron, 02:00 Beijing time) refreshes citations within the OpenAlex daily budget, crawls at most
one new venue from `venues.yaml` per night, and — when the GPU tunnel is up — tags, scores and translates new figures
before rebuilding the site. A venue that fails or returns 0 papers (e.g. not yet published) is retried after 7 days
and does not block the venues after it.

### Hosting the site

`scripts/serve.py` serves the gallery behind Nginx with voting (one vote per browser per figure, per-IP caps), a
cached GitHub star count, region-based default language and a password-protected `/admin/` page with visitor and
vote statistics. See [docs/deploy.md](docs/deploy.md).

## Roadmap

- [x] ICLR, NeurIPS, CVPR, ICCV, ICML robotics papers
- [x] Weekly picks
- [ ] ICRA / IROS
- [ ] "Similar figures" via image embeddings
- [ ] Submit your own paper

**Is your paper on RoboFig?** Open its figure on the site and click **Badge** to copy a
[![Featured on RoboFig](https://fig.leanrobo.com/site/badge.svg)](https://fig.leanrobo.com/site/?ref=badge) badge for your
project page or README.

Suggestions and paper requests are welcome in [issues](../../issues). If you find RoboFig useful, a ★ helps others find it.

## License

Code: [MIT](LICENSE). Figures shown on the live site remain the property of their authors / publishers and are not
part of this repository. Citation counts from [OpenAlex](https://openalex.org) (CC0). IP geolocation on the live site
uses [DB-IP](https://db-ip.com) Lite (CC BY 4.0).
