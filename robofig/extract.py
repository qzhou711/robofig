"""第 3 步：从 PDF 抽取 Figure 1 -> data/figures/<key>/<pid>.png + data/meta/figures.jsonl

思路：
1. 在前 N 页找图注文本块，开头匹配 "Figure 1:" / "Fig. 1." 等。
2. 以图注上边缘为起点，向上聚类图形元素（位图 + 矢量绘图），
   元素间垂直间隙 < GAP 就并入；遇到正文段落就停止。
3. 并入落在区域内的短文本（图内标注），按区域裁剪渲染成 PNG。
4. 如果图注上方没有图形，再尝试图注下方（少数模板图注在上）。
"""
from __future__ import annotations

import re
import time

import pymupdf
from tqdm import tqdm

from .common import (FIGURES_INDEX, figure_path, load_venues, papers_path,
                     pdf_path, read_jsonl, write_jsonl)

MAX_PAGES = 6
GAP = 30          # pt，聚类时允许的最大垂直间隙
LABEL_GAP = 6     # pt，短文本（图内标注）并入时允许的最大间隙
MIN_SIDE = 3      # pt，忽略更细的绘图元素（分隔线等单独不算图形）
BODY_WORDS = 25   # 词数超过该值的文本块视为正文段落
DPI = 200
PAD = 2

# 首页标题区的文本（关键词、作者单位、邮箱）：无论字号都不当作图内标注
FRONTMATTER_RE = re.compile(
    r"^\s*(Keywords|Abstract|Index Terms)\b|@|https?://|github\.io|www\.|Universit|Institut|Laborator|College|"
    r"Department|School of|Inc\.|Research\b.*\b(Lab|Center)", re.IGNORECASE)

CAPTION_RE =re.compile(r"^\s*(Figure|Fig\.?)\s*1\s*[:.|\-–—]", re.IGNORECASE)


def find_caption(page: pymupdf.Page):
    for b in page.get_text("blocks"):
        if b[6] == 0 and CAPTION_RE.match(b[4]):
            return pymupdf.Rect(b[:4]), " ".join(b[4].split())
    # 图注和图内文字被合并成一个文本块时，"Figure 1:" 出现在块中间某一行的开头：从那一行起算图注
    for b in page.get_text("dict")["blocks"]:
        lines = b.get("lines") or []
        for i, ln in enumerate(lines):
            if i and CAPTION_RE.match("".join(sp["text"] for sp in ln["spans"])):
                rect = pymupdf.Rect(ln["bbox"])
                for l2 in lines[i + 1:]:
                    rect |= pymupdf.Rect(l2["bbox"])
                text = " ".join("".join(sp["text"] for sp in l2["spans"]) for l2 in lines[i:])
                return rect, " ".join(text.split())
    return None, None


def graphic_rects(page: pymupdf.Page) -> list[pymupdf.Rect]:
    rects = [pymupdf.Rect(i["bbox"]) for i in page.get_image_info()]
    try:
        rects += list(page.cluster_drawings())
    except Exception:  # noqa: BLE001 旧版 PyMuPDF 回退
        rects += [d["rect"] for d in page.get_drawings()]
    page_area = page.rect.get_area()
    out = []
    for r in rects:
        r = r & page.rect
        if r.is_empty or max(r.width, r.height) < MIN_SIDE:
            continue
        if r.get_area() > 0.9 * page_area:  # 整页背景框
            continue
        out.append(r)
    return out


def body_blocks(page: pymupdf.Page, caption: pymupdf.Rect) -> list[pymupdf.Rect]:
    out = []
    for b in page.get_text("blocks"):
        r = pymupdf.Rect(b[:4])
        if b[6] == 0 and len(b[4].split()) >= BODY_WORDS and r != caption:
            out.append(r)
    return out


def _h_overlap(a: pymupdf.Rect, b: pymupdf.Rect) -> bool:
    return min(a.x1, b.x1) - max(a.x0, b.x0) > 5


def text_blocks(page: pymupdf.Page, caption: pymupdf.Rect):
    """把文本块分成 (labels, others)。

    labels：字号明显小于正文的短文本，视为图内标注，可扩展裁剪区域。
    others：正文字号的文本（标题、作者、Keywords、正文等），用于修边。
    """
    blocks, sizes = [], {}
    for b in page.get_text("dict")["blocks"]:
        if b.get("type") != 0:
            continue
        spans = [s for l in b["lines"] for s in l["spans"] if s["text"].strip()]
        if not spans:
            continue
        for s in spans:
            k = round(s["size"], 1)
            sizes[k] = sizes.get(k, 0) + len(s["text"])
        text = " ".join(s["text"] for s in spans)
        blocks.append((pymupdf.Rect(b["bbox"]), max(s["size"] for s in spans), text))
    body = max(sizes, key=sizes.get) if sizes else 10.0
    labels, others = [], []
    first_page = page.number == 0
    for r, size, text in blocks:
        if r.intersects(caption) and abs(r.y0 - caption.y0) < 2:
            continue
        letters = [c for c in text if c.isalpha()]
        upper = len(letters) >= 15 and sum(c.isupper() for c in letters) / len(letters) > 0.5
        title_like = size >= 1.5 * body and r.width >= 0.4 * page.rect.width
        front = bool(FRONTMATTER_RE.search(text)) or (first_page and (upper or title_like))
        small = size < body - 0.4 and len(text.split()) < BODY_WORDS and not front
        if small:
            labels.append(r)
        else:
            r.strong = front          # 标题区文本：更强的边界
            r.title = first_page and (title_like or upper)  # 论文标题 / ACM 小型大写作者行
            others.append(r)
    return labels, others


def trim_region(region, others, above):
    """正文字号文本若跨在区域外沿上（如作者行、Keywords），把区域边缘推过它。"""
    for _ in range(5):
        moved = False
        for t in others:
            if not _h_overlap(t, region):
                continue
            reach = 20 if getattr(t, "strong", False) else 1  # 标题区文本可深入区域 20pt 仍被修掉
            if above and getattr(t, "title", False) and region.y0 - 1 <= t.y0 \
                    and t.y1 < region.y0 + 0.5 * region.height:
                reach = t.y0 - region.y0 + 1  # 首页标题/作者落在区域上半部（隐形大图形把它包进来了）
            if above and t.y0 < region.y0 + reach and region.y0 - 1 < t.y1 < region.y1:
                region.y0, moved = t.y1 + 1, True
            if not above and t.y1 > region.y1 - 1 and region.y0 < t.y0 < region.y1 + 1:
                region.y1, moved = t.y0 - 1, True
        if not moved:
            break
    return region


def grow_region(caption, graphics, labels, bodies, direction):
    """从图注出发沿 direction（-1 向上 / +1 向下）聚类图形元素。

    元素只要"起点"在图注的那一侧就算候选（外框常常压住图注），最后再按图注边缘裁切。
    """
    above = direction < 0
    side = (lambda r: r.y0 < caption.y0 - 5) if above else (lambda r: r.y1 > caption.y1 + 5)
    gpool = [g for g in graphics if side(g)]
    tpool = [t for t in labels if side(t)]
    region, edge = None, (caption.y0 if above else caption.y1)

    def gap(r):  # 元素与当前区域边缘的距离（重叠为负）
        return edge - r.y1 if above else r.y0 - edge

    def blocked(r):  # 中间隔着正文段落
        lo, hi = (r.y1, edge) if above else (edge, r.y0)
        return any(_h_overlap(b, r) and b.y0 >= lo - 1 and b.y1 <= hi + 1 for b in bodies)

    changed = True
    while changed:
        changed = False
        ref = region if region is not None else caption
        for pool, max_gap, need_region in ((gpool, GAP, False), (tpool, LABEL_GAP, True)):
            for r in list(pool):
                if need_region and region is None:
                    continue
                if gap(r) >= max_gap or not (_h_overlap(r, ref) or _h_overlap(r, caption)):
                    continue
                if need_region and not (region.x0 - 5 <= r.x0 and r.x1 <= region.x1 + 5):
                    continue  # 标注必须横向落在图内
                if blocked(r):
                    continue
                region = pymupdf.Rect(r) if region is None else region | r
                edge = min(edge, r.y0) if above else max(edge, r.y1)
                pool.remove(r)
                changed = True
    if region is not None:  # 不越过图注
        if above:
            region.y1 = min(region.y1, caption.y0 - 1)
        else:
            region.y0 = max(region.y0, caption.y1 + 1)
    return region


def clip_columns(page: pymupdf.Page, region: pymupdf.Rect, caption: pymupdf.Rect) -> pymupdf.Rect:
    """把区域横向限制在版心内（排除 arXiv 竖排水印、页边溢出）；单栏图注则限制在本栏。"""
    xs = [(b["bbox"][0], b["bbox"][2]) for b in page.get_text("dict")["blocks"]
          if b.get("type") == 0 and b["lines"] and b["lines"][0]["dir"] == (1.0, 0.0)
          and b["bbox"][2] - b["bbox"][0] > 100]  # 只看横排、较宽的文本块
    if xs:
        left, right = min(x[0] for x in xs) - 8, max(x[1] for x in xs) + 8
        region.x0, region.x1 = max(region.x0, left), min(region.x1, right)
    mid = page.rect.width / 2
    if caption.x1 < mid + 10 or caption.x0 > mid - 10:  # 图注完全在左/右半栏 -> 图不跨栏
        region.x0 = max(region.x0, caption.x0 - 6)
        region.x1 = min(region.x1, caption.x1 + 6)
    return region


def extract_one(pdf: str):
    doc = pymupdf.open(pdf)
    try:
        for pno in range(min(MAX_PAGES, doc.page_count)):
            page = doc[pno]
            cap, cap_text = find_caption(page)
            if cap is None:
                continue
            graphics = graphic_rects(page)
            labels, others = text_blocks(page, cap)
            bodies = body_blocks(page, cap)
            region, where = grow_region(cap, graphics, labels, bodies, -1), "above"
            if region is not None:
                region = trim_region(region, others, above=True)
            if region is None or region.height < 40:
                region, where = grow_region(cap, graphics, labels, bodies, +1), "below"
                if region is not None:
                    region = trim_region(region, others, above=False)
            if region is None or region.height < 40:
                return None, dict(status="no_graphics", page=pno + 1, caption=cap_text)
            # 横向裁切：位图常有超出可见区域的部分（溢到页边/邻栏）
            region = clip_columns(page, region, cap)
            # 若图注比图形更宽（跨栏图），横向扩到图注宽度
            region.x0 = min(region.x0, cap.x0) if cap.width > region.width * 1.5 else region.x0
            region.x1 = max(region.x1, cap.x1) if cap.width > region.width * 1.5 else region.x1
            clip = region + (-PAD, -PAD, PAD, PAD)
            if where == "above":
                clip.y1 = min(clip.y1, cap.y0 - 0.5)
            else:
                clip.y0 = max(clip.y0, cap.y1 + 0.5)
            for t in others:  # PAD 不要把外面的文字带进来
                if _h_overlap(t, region) and t.y1 <= region.y0 + 1:
                    clip.y0 = max(clip.y0, t.y1 + 0.5)
                if _h_overlap(t, region) and t.y0 >= region.y1 - 1:
                    clip.y1 = min(clip.y1, t.y0 - 0.5)
            clip &= page.rect
            pix = page.get_pixmap(clip=clip, dpi=DPI)
            info = dict(status="ok", page=pno + 1, caption=cap_text, caption_pos=where,
                        bbox=[round(v, 1) for v in clip], width=pix.width, height=pix.height,
                        page_frac=round(clip.get_area() / page.rect.get_area(), 3))
            return pix, info
        return None, dict(status="no_caption")
    finally:
        doc.close()


def run(keys: list[str] | None = None, limit: int | None = None, force: bool = False) -> None:
    index = {(r["key"], r["pid"]): r for r in read_jsonl(FIGURES_INDEX)}
    for key in load_venues():
        if keys and key not in keys:
            continue
        papers = read_jsonl(papers_path(key))[:limit]
        stats: dict[str, int] = {}
        for p in tqdm(papers, desc=f"[extract] {key}"):
            src, dst = pdf_path(key, p["pid"]), figure_path(key, p["pid"])
            if not src.exists():
                continue
            if not force and (key, p["pid"]) in index and dst.exists():
                stats["cached"] = stats.get("cached", 0) + 1
                continue
            t0 = time.time()
            try:
                pix, info = extract_one(str(src))
            except Exception as e:  # noqa: BLE001 坏 PDF 不影响整体
                pix, info = None, dict(status="error", error=str(e)[:200])
            if pix is not None:
                dst.parent.mkdir(parents=True, exist_ok=True)
                pix.save(str(dst))
                info["image"] = str(dst.relative_to(dst.parents[2]))  # figures/<key>/<pid>.png
            info.update(key=key, pid=p["pid"], venue=p["venue"], year=p["year"],
                        title=p["title"], authors=p["authors"], page_url=p["page_url"],
                        pdf_url=p["pdf_url"], secs=round(time.time() - t0, 2))
            index[(key, p["pid"])] = info
            stats[info["status"]] = stats.get(info["status"], 0) + 1
        print(f"[extract] {key}: {stats}")
    write_jsonl(FIGURES_INDEX, sorted(index.values(), key=lambda r: (r["key"], r["pid"])))
