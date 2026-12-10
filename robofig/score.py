"""第一张图的多维度质量打分（本地视觉模型，3090 上跑）。

两种方式：
- rubric：逐张按 5 个维度打 1–5 分（每档有文字描述），先写理由再给分；结果追加到 data/meta/scores.jsonl。
- pair：两张图比哪张更好，左右换位各问一次，两次一致才算数；用于头部精排和校准。

总分 = 各维度加权（WEIGHTS），映射到 0–100。
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path

import requests

from .common import DATA, FIGURES_INDEX, META, read_jsonl
from .tag import _encode

SCORES = META / "scores.jsonl"
SCORE_VERSION = "s2"  # s1 → s2：加入"画面内容"维度，按 30 对人工校准调整权重

DIMS = {
    "substance": ("Visual substance", "Does it show real, concrete content of the work — robots, scenes, renders, results, data — rather than only abstract boxes, icons and text?",
                  "1 = only abstract boxes, arrows, icons or text; 3 = some real imagery or results next to schematic parts; "
                  "5 = rich, substantial real imagery and results that visibly demonstrate what the work achieves"),
    "clarity": ("Message clarity", "Within 5 seconds, can a reader tell what the paper does or shows?",
                "1 = no clear point, the key idea cannot be found; 3 = the idea is there but takes effort to dig out; "
                "5 = the core idea or effect is obvious at a glance"),
    "hierarchy": ("Visual hierarchy", "Is there a clear focal point and reading order?",
                  "1 = everything has equal weight, arrows everywhere, no entry point; 3 = a reading order exists but "
                  "several elements compete; 5 = one dominant subject and an effortless reading path"),
    "craft": ("Craft & polish", "Are color, alignment, typography and spacing deliberate and consistent?",
              "1 = pasted screenshots, clashing colors, misaligned or blurry text; 3 = tidy but generic, default-looking; "
              "5 = a purposeful palette, precise alignment, consistent style, clearly designed with care"),
    "readability": ("Readability", "Shrunk to one column width, are the text and key details still legible?",
                    "1 = lots of tiny text, low contrast, crucial details too small; 3 = mostly legible with some tiny "
                    "labels; 5 = little, large text and key details enlarged or zoomed in"),
    "appeal": ("Appeal & memorability", "Would it make a researcher want to read the paper? Is it memorable?",
               "1 = bland, interchangeable with many papers; 3 = pleasant but unremarkable; "
               "5 = impressive, striking visuals (e.g. compelling real results) or a clever way of showing the idea that sticks in memory"),
}
# 校准（2026-12-10，30 对）：人更偏好画面丰富、有真实图像和结果的图；单看"清晰"、"可读性"与人的选择几乎无关
WEIGHTS = {"substance": 0.30, "appeal": 0.30, "craft": 0.20, "hierarchy": 0.10, "clarity": 0.10, "readability": 0.0}  # 可读性仍打分展示，但和人的选择反相关，不计入总分

RUBRIC_PROMPT = """You are a strict senior reviewer of scientific figure design. Below is the FIRST figure (the "teaser") of a research paper.
Paper title: {title}

Rate the figure's design on six dimensions, 1–5 each. Be critical and use the full scale: a typical paper figure is a 3;
give 5 only to figures that would stand out among the best of a top venue, and 1–2 to figures with real problems.
Judge the design, not the research.

{dims}

For each dimension write one short, specific reason (under 20 words) and then the score."""

PAIR_PROMPT = """You are a strict senior reviewer of scientific figure design. Below are the FIRST figures (teasers) of two research papers:
image 1 is figure A ("{ta}"), image 2 is figure B ("{tb}").

Which is the better-designed first figure overall? Consider, in this order of importance: message clarity (can you tell what
the paper does in 5 seconds), appeal (does it make you want to read the paper), visual hierarchy, craft and polish, readability
at column width. Judge the design, not the research. Give a one-sentence reason, then the winner "A" or "B"."""


def _dims_text() -> str:
    return "\n".join(f"- {k} ({n}): {q}\n  {lv}" for k, (n, q, lv) in DIMS.items())


RUBRIC_SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "object", "properties": {
        "reason": {"type": "string", "maxLength": 160},
        "score": {"type": "integer", "minimum": 1, "maximum": 5}}, "required": ["reason", "score"]} for k in DIMS},
    "required": list(DIMS),
}
PAIR_SCHEMA = {"type": "object", "properties": {"reason": {"type": "string", "maxLength": 240},
                                                "winner": {"type": "string", "enum": ["A", "B"]}},
               "required": ["reason", "winner"]}


def total(s: dict) -> float:
    """加权总分，1–5 分映射到 0–100。"""
    return round((sum(WEIGHTS[k] * s[k] for k in DIMS if k in s) - 1) / 4 * 100, 1)


def _img(fig: dict) -> dict:
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _encode(DATA / fig["image"])}}


def _ask(url: str, content: list, schema: dict, max_tokens: int) -> dict:
    body = {"messages": [{"role": "user", "content": content}], "temperature": 0.1, "max_tokens": max_tokens,
            "response_format": {"type": "json_object", "schema": schema}}
    r = requests.post(f"{url}/v1/chat/completions", json=body, timeout=600)
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])


def rubric_one(fig: dict, url: str) -> dict:
    prompt = RUBRIC_PROMPT.format(title=fig["title"], dims=_dims_text())
    return _ask(url, [_img(fig), {"type": "text", "text": prompt}], RUBRIC_SCHEMA, 500)


def pair_once(a: dict, b: dict, url: str) -> dict:
    prompt = PAIR_PROMPT.format(ta=a["title"][:120], tb=b["title"][:120])
    return _ask(url, [_img(a), _img(b), {"type": "text", "text": prompt}], PAIR_SCHEMA, 200)


def pair(a: dict, b: dict, url: str) -> dict:
    """换位各问一次。返回 winner: 'a' / 'b' / 'tie'（两次不一致）。"""
    r1 = pair_once(a, b, url)
    r2 = pair_once(b, a, url)
    w1 = "a" if r1["winner"] == "A" else "b"
    w2 = "a" if r2["winner"] == "B" else "b"
    return {"winner": w1 if w1 == w2 else "tie", "reason": r1["reason"], "reason_swapped": r2["reason"]}


def run(url: str, limit: int | None = None, sample: int | None = None, seed: int = 0) -> None:
    """逐张打分，可续跑（同一 SCORE_VERSION 已打过的跳过）。sample 给数字时随机抽这么多张。"""
    figs = [f for f in read_jsonl(FIGURES_INDEX) if f.get("status") == "ok" and not f.get("rejected")]
    done = {(s["key"], s["pid"]) for s in read_jsonl(SCORES) if s.get("score_version") == SCORE_VERSION}
    if sample:
        random.Random(seed).shuffle(figs)
        figs = figs[:sample]
    todo = [f for f in figs if (f["key"], f["pid"]) not in done][:limit]
    print(f"[score] {len(todo)} to score ({len(done)} done) -> {SCORES}", flush=True)
    fails = 0
    for i, f in enumerate(todo, 1):
        t0 = time.time()
        try:
            res = rubric_one(f, url)
            fails = 0
        except Exception as e:  # noqa: BLE001 单张失败下次续跑重试
            print(f"  fail {f['key']}/{f['pid']}: {str(e)[:120]}", flush=True)
            fails += 1
            if fails >= 3:
                raise SystemExit("[score] 3 consecutive failures, stopping")
            continue
        s = {k: res[k]["score"] for k in DIMS}
        row = dict(key=f["key"], pid=f["pid"], score_version=SCORE_VERSION, secs=round(time.time() - t0, 1),
                   **s, reasons={k: res[k]["reason"] for k in DIMS}, total=total(s))
        with open(SCORES, "a") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"  [{i}/{len(todo)}] {f['key']}/{f['pid']} {row['secs']}s "
              + " ".join(f"{k[:3]}={s[k]}" for k in DIMS) + f" -> {row['total']}", flush=True)


# ---------- 网站排序用的推荐分 ----------
# 两轮人工校准（2026-12-10，共 41 对有明确偏好）：最稳定的信号是"图里有几类真实图像"（标签里的实拍 / 仿真 / 3D 渲染 / 视频帧），
# 两轮分别 11/15、12/13；模型的主观总分单独用时第二轮只有 55%。二者 6:4 混合后两轮合计 32/41 = 78%（权重 0.5–0.8 结果相同）。
IMAGERY = {"real_photo", "simulation_render", "3d_render", "video_frames"}
IMAGERY_WEIGHT = 0.6


def recommend(tag: dict | None, s: dict | None) -> float | None:
    """推荐分 0–100；没有标签或没有打分时返回 None。"""
    if not tag or not s:
        return None
    im = min(len(IMAGERY & set(tag.get("visual_elements") or [])), 3) / 3 * 100
    return round(IMAGERY_WEIGHT * im + (1 - IMAGERY_WEIGHT) * total(s), 1)
