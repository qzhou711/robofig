"""每周精选：AI 初选候选 → 管理员在 /admin/picks 审核、改点评 → 发布到网站精选页 + 生成小红书配图。

文件：
  data/picks/drafts/<week>.json   草稿（候选 + 点评初稿，可反复保存）
  data/picks/<week>.json          已发布的一期
  data/picks/xhs/<week>/NN.jpg    小红书配图（3:4，1080x1440）

命令行：
  python -m robofig picks propose [--week 2026-W50] [--n 10]
  python -m robofig picks publish [--week ...]
"""
from __future__ import annotations

import json
import random
import re
import textwrap
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .common import DATA, llm_base

PICKS = DATA / "picks"
DRAFTS = PICKS / "drafts"
XHS = PICKS / "xhs"
N_PICK = 6          # 默认勾选几张
CST = timezone(timedelta(hours=8))  # 按北京时间算"本周"


# ---------- 期号 ----------
def week_id(d: date | None = None) -> str:
    d = d or datetime.now(CST).date()
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def week_range(week: str) -> tuple[date, date]:
    y, w = week.split("-W")
    mon = date.fromisocalendar(int(y), int(w), 1)
    return mon, mon + timedelta(days=6)


def published() -> list[dict]:
    """已发布的各期，最新在前。"""
    out = [json.loads(p.read_text()) for p in sorted(PICKS.glob("*-W*.json"))]
    return sorted(out, key=lambda x: x["week"], reverse=True)


def issue_no(week: str) -> int:
    weeks = sorted({p["week"] for p in published()} | {week})
    return weeks.index(week) + 1


# ---------- 候选 ----------
def _score(r: dict, votes: int) -> float:
    s = votes * 3.0
    s += min(len(r.get("design_takeaways") or []), 3) * 0.6
    s += 0.5 if r.get("description") else 0
    s += 0.4 if r.get("figure_role") in ("concept_teaser", "results_showcase", "pipeline_framework") else 0
    return s + random.random() * 1.5  # 让每周的候选有变化


def _comment_llm(r: dict, url: str) -> dict | None:
    """用视觉模型看图写点评初稿；失败时返回 None。"""
    prompt = (
        "You are a design critic for robotics research papers. Look at this paper's Figure 1 and write a short, "
        "specific comment on WHY this figure works well (layout, visual hierarchy, color, how it conveys the idea). "
        "2 sentences, concrete, no hype. Return JSON {\"en\": ..., \"zh\": ...} where zh is natural Chinese (not a "
        "literal translation, ~60 characters).\n\n"
        f"Title: {r['title']}\nDescription: {r.get('description', '')}\n"
        f"Design takeaways: {'; '.join(r.get('design_takeaways') or [])}"
    )
    content: list = [{"type": "text", "text": prompt}]
    try:
        from .tag import _encode
        content.insert(0, {"type": "image_url",
                           "image_url": {"url": "data:image/jpeg;base64," + _encode(DATA / r["image"])}})
    except Exception:  # noqa: BLE001 —— 读图失败就只用文字
        pass
    body = json.dumps({"messages": [{"role": "user", "content": content}], "temperature": 0.5,
                       "max_tokens": 300, "response_format": {"type": "json_object"}}).encode()
    try:
        req = urllib.request.Request(url + "/v1/chat/completions", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as f:
            j = json.loads(json.loads(f.read())["choices"][0]["message"]["content"])
        return {"zh": str(j.get("zh", "")).strip(), "en": str(j.get("en", "")).strip()}
    except Exception:  # noqa: BLE001 —— 任何失败都退回模板初稿
        return None


def _comment_fallback(r: dict) -> dict:
    tk = r.get("design_takeaways") or []
    return {"zh": "", "en": " ".join(tk[:2])}


def propose(week: str | None = None, n: int = 10, use_llm: bool | None = None) -> Path:
    """use_llm=None：3090 在线就自动用它写点评初稿（几秒一条），不在线则用模板；True：本机 CPU 也用。"""
    url = llm_base(gpu_only=not use_llm) if use_llm is not False else None
    from .gallery import load_rows
    from .sitedb import SiteDB
    week = week or week_id()
    rows = [r for r in load_rows() if r.get("figure_role") and r.get("thumb")]
    seen = {p["id"] for issue in published() for p in issue["picks"]}
    counts = SiteDB().counts()
    pool = sorted((r for r in rows if f"{r['key']}/{r['pid']}" not in seen),
                  key=lambda r: _score(r, counts.get(f"{r['key']}/{r['pid']}", 0)), reverse=True)
    chosen, used = [], {"topic": {}, "venue": {}, "layout": {}}
    # 贪心挑选，同主题 / 会议 / 版式不扎堆；候选不够时逐轮放宽
    for limits in ((2, max(3, n // 2), 2), (3, n, 3), (n, n, n)):
        for r in pool:
            if r in chosen:
                continue
            keys = {"topic": (r.get("topics") or ["other"])[0], "venue": r["venue"], "layout": r.get("layout")}
            if any(used[k].get(v, 0) >= lim for (k, v), lim in zip(keys.items(), limits)):
                continue
            chosen.append(r)
            for k, v in keys.items():
                used[k][v] = used[k].get(v, 0) + 1
            if len(chosen) >= n:
                break
        if len(chosen) >= n:
            break
    cands = []
    for i, r in enumerate(chosen):
        c = (_comment_llm(r, url) if url else None) or _comment_fallback(r)
        cands.append({"id": f"{r['key']}/{r['pid']}", "selected": i < N_PICK, **c})
    no = issue_no(week)
    draft = {"week": week, "title_zh": f"第 {no} 期", "title_en": f"Issue {no}",
             "intro_zh": "", "intro_en": "", "candidates": cands}
    DRAFTS.mkdir(parents=True, exist_ok=True)
    out = DRAFTS / f"{week}.json"
    out.write_text(json.dumps(draft, ensure_ascii=False, indent=1))
    print(f"[picks] {len(cands)} candidates -> {out}")
    return out


def load_draft(week: str) -> dict | None:
    p = DRAFTS / f"{week}.json"
    return json.loads(p.read_text()) if p.exists() else None


def save_draft(d: dict) -> None:
    DRAFTS.mkdir(parents=True, exist_ok=True)
    (DRAFTS / f"{d['week']}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))


def publish(week: str) -> dict:
    """草稿里勾选的图 → 已发布的一期；随后生成小红书配图并重建网站。"""
    d = load_draft(week)
    if not d:
        raise SystemExit(f"[picks] no draft for {week}")
    picks = [{"id": c["id"], "zh": c.get("zh", ""), "en": c.get("en", "")} for c in d["candidates"] if c.get("selected")]
    if not picks:
        raise SystemExit("[picks] nothing selected")
    issue = {k: d.get(k, "") for k in ("week", "title_zh", "title_en", "intro_zh", "intro_en")}
    issue.update(no=issue_no(week), published=datetime.now(CST).isoformat(timespec="minutes"), picks=picks)
    (PICKS / f"{week}.json").write_text(json.dumps(issue, ensure_ascii=False, indent=1))
    render_xhs(issue)
    from . import gallery
    gallery.run()
    print(f"[picks] published {week}: {len(picks)} figures")
    return issue


# ---------- 小红书配图 ----------
W, H = 1080, 1440
FONT_DIR = Path("/usr/share/fonts/opentype/noto")
BRAND = ((47, 123, 240), (162, 75, 223), (242, 112, 74))


def _font(size: int, bold: bool = False):
    from PIL import ImageFont
    f = FONT_DIR / ("NotoSansCJK-Bold.ttc" if bold else "NotoSansCJK-Regular.ttc")
    return ImageFont.truetype(str(f), size, index=2)  # index 2 = SC


def _wrap(draw, text: str, font, width: int, max_lines: int) -> list[str]:
    """按像素宽度换行（中英混排都可用；英文不拆单词）；超出行数时末行加省略号。"""
    toks, lines, cur, i = _tokens(text), [], "", 0
    while i < len(toks):
        trial = cur + toks[i]
        if draw.textlength(trial, font=font) <= width or not cur:
            cur, i = trial, i + 1
        else:
            lines.append(cur.rstrip())
            cur = toks[i].lstrip()
            i += 1
            if len(lines) == max_lines:
                break
    if len(lines) < max_lines and cur:
        lines.append(cur.rstrip())
        cur = ""
    if i < len(toks) or cur:  # 还有没放下的内容
        while lines[-1] and draw.textlength(lines[-1] + "…", font=font) > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] = lines[-1].rstrip() + "…"
    return lines


SUP = str.maketrans("0123456789+-n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ")


def plain_title(t: str) -> str:
    """论文标题里的简单 LaTeX（如 D$^3$RoMa、π0）转成普通文字。"""
    t = re.sub(r"\$\^\{?([0-9+\-n]+)\}?\$", lambda m: m.group(1).translate(SUP), t)
    t = re.sub(r"\$\\?([A-Za-z]+)_\{?([0-9.]+)\}?\$", lambda m: {"pi": "π"}.get(m.group(1), m.group(1)) + m.group(2), t)
    return t.replace("$", "")


def _clean(text: str) -> str:
    """字体里没有的符号换成常见字符。"""
    return text.replace("✕", "×").replace("→", "→")


def _tokens(text: str) -> list[str]:
    out, word = [], ""
    for ch in text:
        if ch.isascii() and not ch.isspace():
            word += ch
            continue
        if word:
            out.append(word)
            word = ""
        out.append(ch)
    if word:
        out.append(word)
    return out


def _gradient(size, stops=((234, 241, 255), (243, 236, 253), (253, 238, 230))):
    from PIL import Image
    w, h = size
    g = Image.new("RGB", (w, 1))
    for x in range(w):
        t = x / (w - 1) * (len(stops) - 1)
        i = min(int(t), len(stops) - 2)
        f = t - i
        g.putpixel((x, 0), tuple(round(stops[i][k] * (1 - f) + stops[i + 1][k] * f) for k in range(3)))
    return g.resize((w, h))


def _mark(img, x: int, y: int, s: int) -> None:
    """渐变 F 方块 logo。"""
    from PIL import Image, ImageDraw
    sq = _gradient((s, s), BRAND).rotate(-45, expand=False)
    m = Image.new("L", (s, s), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, s - 1, s - 1), radius=s // 4, fill=255)
    img.paste(sq, (x, y), m)
    d = ImageDraw.Draw(img)
    f = _font(int(s * 0.62), True)
    d.text((x + s / 2, y + s / 2), "F", font=f, fill="white", anchor="mm")


def _card(img, src: Path, box: tuple[int, int, int, int], pad: int = 16):
    """白色圆角卡片里放一张图（等比缩放居中）。"""
    from PIL import Image, ImageDraw, ImageFilter
    x0, y0, x1, y1 = box
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((x0, y0 + 10, x1, y1 + 10), radius=22, fill=(40, 30, 80, 46))
    img.paste(sh.filter(ImageFilter.GaussianBlur(18)), (0, 0), sh.filter(ImageFilter.GaussianBlur(18)))
    ImageDraw.Draw(img).rounded_rectangle(box, radius=22, fill="white")
    fig = Image.open(src).convert("RGB")
    fig.thumbnail((x1 - x0 - 2 * pad, y1 - y0 - 2 * pad), Image.LANCZOS)
    img.paste(fig, (x0 + (x1 - x0 - fig.width) // 2, y0 + (y1 - y0 - fig.height) // 2))


def render_xhs(issue: dict) -> list[Path]:
    from PIL import Image, ImageDraw
    from .gallery import load_rows
    rows = {f"{r['key']}/{r['pid']}": r for r in load_rows()}
    out_dir = XHS / issue["week"]
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.jpg"):
        old.unlink()
    mon, sun = week_range(issue["week"])
    picks = [p for p in issue["picks"] if p["id"] in rows]
    files = []

    # 封面
    img = _gradient((W, H))
    d = ImageDraw.Draw(img)
    _mark(img, 80, 84, 64)
    d.text((164, 116), "RoboFig", font=_font(44, True), fill=(60, 60, 90), anchor="lm")
    d.text((80, 230), "本周机器人论文", font=_font(92, True), fill=(28, 28, 40))
    d.text((80, 345), "Figure 1 精选", font=_font(92, True), fill=(47, 91, 211))
    d.text((80, 478), f"第 {issue['no']} 期 · {mon:%Y.%m.%d} – {sun:%m.%d} · {len(picks)} 张好图",
           font=_font(36), fill=(90, 90, 110))
    cw, ch, gap, top = 440, 330, 40, 580
    fit = sorted(picks, key=lambda p: abs((rows[p["id"]]["width"] or 4) / (rows[p["id"]]["height"] or 3) - cw / ch))
    for i, p in enumerate(fit[:4]):
        r = rows[p["id"]]
        x, y = 80 + (i % 2) * (cw + gap), top + (i // 2) * (ch + gap)
        _card(img, DATA / r["big"], (x, y, x + cw, y + ch), pad=12)
    d = ImageDraw.Draw(img)
    d.text((W / 2, H - 70), "fig.leanrobo.com · 841 张顶会论文主图可筛选", font=_font(32), fill=(80, 80, 110), anchor="mm")
    files.append(out_dir / "00_cover.jpg")
    img.save(files[-1], quality=90)

    # 每张图一页
    for i, p in enumerate(picks, 1):
        r = rows[p["id"]]
        img = Image.new("RGB", (W, H), (246, 246, 244))
        d = ImageDraw.Draw(img)
        _mark(img, 64, 56, 44)
        d.text((122, 78), f"RoboFig 精选 · 第 {issue['no']} 期", font=_font(30, True), fill=(60, 60, 90), anchor="lm")
        d.text((W - 64, 78), f"{i} / {len(picks)}", font=_font(30), fill=(120, 120, 130), anchor="rm")
        ar = (r["height"] or 3) / (r["width"] or 4)
        card_h = int(min(760, max(300, (W - 136) * ar + 40)))
        t_lines = _wrap(d, plain_title(r["title"]), _font(38, True), W - 128, 2)
        lines = _wrap(d, _clean(p.get("zh") or p.get("en") or ""), _font(36), W - 160, 6)
        block = card_h + 44 + 72 + 54 * len(t_lines) + 18 + 56 * len(lines)
        top = 136 + max(0, (H - 150 - 136 - block) // 2)  # 内容块在页眉与页脚之间垂直居中
        _card(img, DATA / r["big"], (48, top, W - 48, top + card_h), pad=20)
        d = ImageDraw.Draw(img)
        y = top + card_h + 44
        venue = f"{r['venue']} {r['year']}"
        tw = d.textlength(venue, font=_font(28, True))
        d.rounded_rectangle((64, y, 64 + tw + 36, y + 48), radius=24, fill=(234, 240, 255))
        d.text((82, y + 24), venue, font=_font(28, True), fill=(31, 69, 173), anchor="lm")
        y += 72
        for ln in t_lines:
            d.text((64, y), ln, font=_font(38, True), fill=(28, 28, 40))
            y += 54
        y += 18
        d.rounded_rectangle((64, y + 6, 70, y + 56 * len(lines) - 6), radius=3, fill=(47, 91, 211))
        for ln in lines:
            d.text((92, y), ln, font=_font(36), fill=(55, 55, 70))
            y += 56
        authors = ", ".join(r.get("authors") or [])
        d.text((64, H - 112), textwrap.shorten("图源：" + authors, 60, placeholder="…"), font=_font(24), fill=(140, 140, 150))
        d.text((64, H - 72), "版权归原作者，仅供学习交流 · fig.leanrobo.com", font=_font(24), fill=(140, 140, 150))
        files.append(out_dir / f"{i:02d}.jpg")
        img.save(files[-1], quality=90)
    print(f"[picks] {len(files)} xhs images -> {out_dir}")
    return files


def run(argv: list[str]) -> None:
    import argparse
    ap = argparse.ArgumentParser(prog="robofig picks")
    ap.add_argument("action", choices=["propose", "publish", "xhs"])
    ap.add_argument("--week", default=None)
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--llm", action="store_true", default=None, help="3090 不在线时也用本机 CPU 模型写点评初稿（慢）")
    a = ap.parse_args(argv)
    week = a.week or week_id()
    if a.action == "propose":
        propose(week, a.n, a.llm)
    elif a.action == "publish":
        publish(week)
    else:
        issue = json.loads((PICKS / f"{week}.json").read_text())
        render_xhs(issue)
