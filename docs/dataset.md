# RoboFig metadata dataset

Annotations for the teaser figures (Figure 1) on https://fig.leanrobo.com: one record per figure, 4,476 records in
the 2026-12-11 release. Download from [GitHub Releases](https://github.com/qzhou711/robofig/releases).

**No images, PDFs, captions or abstracts are included**: those belong to the papers' authors / publishers. Each
record gives the figure's location in the PDF (page + bounding box), so you can crop it from the original PDF yourself.

## Files

| File | Contents |
|---|---|
| `robofig-metadata-<date>.jsonl.gz` | full records, one JSON object per line |
| `robofig-metadata-<date>.csv` | the most common fields, flattened (lists joined with `;`) |

Regenerate with `python -m robofig export` (writes to `data/export/`).

## Fields

| Field | Meaning |
|---|---|
| `id` | `<venue_key>/<paper id>`, unique; also the figure's link on the site (`site_url`) |
| `venue`, `year`, `venue_key` | e.g. `CoRL`, `2024`, `corl2024`. `Top-cited` = most-cited robotics papers of 2026 (OpenAlex) |
| `title`, `authors` | as listed by the venue |
| `paper_url`, `pdf_url` | the paper's page and the PDF the figure was cut from |
| `arxiv_id`, `doi`, `openreview`, `openalex` | identifiers when known |
| `cited_by`, `cited_by_date` | OpenAlex citation count and the date it was fetched |
| `figure.page` | 1-based page number of Figure 1 in `pdf_url` |
| `figure.bbox_pt` | `[x0, y0, x1, y1]` in PDF points, origin top-left (PyMuPDF convention); render at 200 DPI to match `width_px_200dpi` / `height_px_200dpi` |
| `figure.caption_position` | whether the caption sits `above` or `below` the figure region |
| `topics` | research topics from transparent keyword rules (`robofig/topics.py`) |
| `tags.figure_role`, `tags.secondary_role` | e.g. `teaser_concept`, `pipeline_framework`, `results_showcase`, `architecture`… |
| `tags.layout` | e.g. `single_hero_image`, `multi_panel_abc`, `left_to_right_flow`… |
| `tags.visual_elements` | e.g. `real_photo`, `simulation_render`, `3d_render`, `video_frames`, `chart_plot`, `diagram_icons`, `text_blocks` |
| `tags.background`, `tags.shows_efficiency_number` | light / dark / mixed; whether the figure shows speed, memory or cost numbers |
| `tags.description`, `tags.design_takeaways` | short description and 2–4 design takeaways (English); `*_zh` are Chinese translations |
| `tags.model` | the vision-language model that wrote the tags (Qwen4-35B-A3B) |
| `design_score.*` | 1–5 ratings on `substance`, `clarity`, `hierarchy`, `craft`, `readability`, `appeal`, with a one-sentence reason each; `total` is the weighted 0–100 score |
| `design_pick_score` | the site's default "Design picks" ranking: variety of real imagery 60% + `total` 40% |

All tags and scores are model outputs, not human judgments. They are useful for search and rough statistics, but
individual labels can be wrong. Score weights were calibrated against a small set of human pairwise choices
(`experiments/score_calib/`).

## How papers were selected

CoRL, RSS and SIGGRAPH / SIGGRAPH Asia: all papers whose PDF yielded a Figure 1. CVPR, ICCV, ICLR, ICML, NeurIPS:
only robotics & embodied-AI papers (keyword pre-filter + LLM check, "when in doubt, include"), so expect some
borderline vision papers. Top-cited: the 200 most-cited 2026 robotics papers on OpenAlex that have an arXiv version,
minus those already listed under a venue.

## License and attribution

- Tags, descriptions, takeaways and scores: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Please cite
  or link "RoboFig (https://github.com/qzhou711/robofig)".
- Citation counts and OpenAlex ids: from [OpenAlex](https://openalex.org), CC0.
- Titles, authors and links are bibliographic facts from the venues.
- The figures themselves are **not** licensed by this dataset; they remain the property of their authors / publishers.

Authors who want their paper removed can [open an issue](https://github.com/qzhou711/robofig/issues).
