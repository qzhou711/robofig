"""导出公开的元数据数据集（不含图片、PDF、图注原文、摘要）-> data/export/

用法：python -m robofig export
输出：
  robofig-metadata-<日期>.jsonl.gz   每张主图一行，完整字段（见 docs/dataset.md）
  robofig-metadata-<日期>.csv         常用字段的平铺版，方便用表格软件看
图片版权归论文作者 / 出版方，所以只给出图在 PDF 中的位置（页码 + 边框），需要图的人可以从原 PDF 自己裁出来。
"""
from __future__ import annotations

import csv
import gzip
import json
from datetime import date

from . import score
from .common import DATA, FIGURES_INDEX, META, read_jsonl
from .topics import TOPICS_PATH

OUT = DATA / "export"
TAG_FIELDS = ["figure_role", "secondary_role", "layout", "visual_elements", "background", "shows_efficiency_number",
              "description", "design_takeaways"]


def _by_id(path, cond=lambda x: True) -> dict:
    return {(x["key"], x["pid"]): x for x in read_jsonl(path) if cond(x)} if path.exists() else {}


def run() -> None:
    papers = {}
    for f in sorted((META / "papers").glob("*.jsonl")):
        for p in read_jsonl(f):
            papers[(p["key"], p["pid"])] = p
    tags, zh = _by_id(META / "tags.jsonl"), _by_id(META / "tags_zh.jsonl")
    topics = _by_id(TOPICS_PATH)
    scores = _by_id(score.SCORES, lambda x: x.get("score_version") == score.SCORE_VERSION)
    cites = json.loads((META / "cites.json").read_text()) if (META / "cites.json").exists() else {}

    rows = []
    for fg in read_jsonl(FIGURES_INDEX):
        if fg.get("status") != "ok":
            continue
        k = (fg["key"], fg["pid"])
        p, t, s, c = papers.get(k, {}), tags.get(k), scores.get(k), cites.get(f"{k[0]}/{k[1]}", {})
        r = {
            "id": f"{k[0]}/{k[1]}", "venue": fg.get("venue") or p.get("venue"), "year": fg.get("year") or p.get("year"),
            "venue_key": k[0], "title": p.get("title") or fg.get("title"), "authors": p.get("authors") or fg.get("authors"),
            "paper_url": p.get("page_url"), "pdf_url": p.get("pdf_url"), "arxiv_id": p.get("arxiv_id"),
            "doi": p.get("doi"), "openreview": p.get("openreview"),
            "openalex": c.get("oa") or p.get("openalex"), "cited_by": c.get("cites", p.get("cites")),
            "cited_by_date": c.get("t"),
            "figure": {"page": fg.get("page"), "bbox_pt": fg.get("bbox"), "caption_position": fg.get("caption_pos"),
                       "width_px_200dpi": fg.get("width"), "height_px_200dpi": fg.get("height")},
            "topics": (topics.get(k) or {}).get("topics", []),
            "site_url": f"https://fig.leanrobo.com/site/#fig={k[0]}/{k[1]}",
        }
        if t:
            r["tags"] = {f: t.get(f) for f in TAG_FIELDS} | {"model": t.get("model")}
            if zh.get(k):
                r["tags"]["description_zh"] = zh[k].get("description_zh")
                r["tags"]["design_takeaways_zh"] = zh[k].get("design_takeaways_zh")
        if s:
            r["design_score"] = {d: s.get(d) for d in score.DIMS} | {
                "total": s.get("total"), "reasons": s.get("reasons"), "version": s.get("score_version")}
            r["design_pick_score"] = score.recommend(t, s)
        rows.append(r)

    OUT.mkdir(parents=True, exist_ok=True)
    stem = OUT / f"robofig-metadata-{date.today().isoformat()}"
    with gzip.open(f"{stem}.jsonl.gz", "wt", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    cols = ["id", "venue", "year", "title", "arxiv_id", "doi", "cited_by", "topics", "figure_role", "layout",
            "visual_elements", "background", "design_total", "design_pick_score", "paper_url", "site_url"]
    with open(f"{stem}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            t, s = r.get("tags") or {}, r.get("design_score") or {}
            w.writerow([r["id"], r["venue"], r["year"], r["title"], r["arxiv_id"], r["doi"], r["cited_by"],
                        ";".join(r["topics"]), t.get("figure_role"), t.get("layout"), ";".join(t.get("visual_elements") or []),
                        t.get("background"), s.get("total"), r.get("design_pick_score"), r["paper_url"], r["site_url"]])
    print(f"[export] {len(rows)} figures -> {stem}.jsonl.gz, .csv")
