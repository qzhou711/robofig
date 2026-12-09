"""看图打标签：本地视觉模型（llama-server，OpenAI 兼容接口）-> data/meta/tags.jsonl

只让视觉模型判断"看图才知道"的维度：图的作用、版式、视觉元素、底色、是否有效率数字、描述、设计要点。
研究主题由 topics.py 用文字判断；审美评分不由本地小模型做（测试显示无区分度）。

前提：scripts/tag_server.sh 已启动模型服务（默认 127.0.0.1:8080）。
可断点续跑：已打过标签的图跳过（同一 PROMPT_VERSION 下）。
"""
from __future__ import annotations

import base64
import io
import json
import time
from pathlib import Path

import requests
from PIL import Image

from .common import DATA, FIGURES_INDEX, META, read_jsonl

TAGS = META / "tags.jsonl"
PROMPT_VERSION = "v2"
MAX_SIDE = 768

ROLES = {
    "teaser_concept": "illustrates the core idea or motivating problem at a high level (e.g. a striking example or a before/after contrast); few technical details",
    "pipeline_framework": "shows the method as stages/modules connected by arrows, from inputs to outputs",
    "architecture": "shows the internals of a neural network or model (layers, blocks, tokens, attention)",
    "results_showcase": "mainly displays many qualitative outputs/results of the method",
    "comparison_vs_baseline": "places the method's outputs next to baselines/other methods to compare",
    "performance_plot": "dominated by quantitative charts (curves, bars, scatter, Pareto plots)",
    "task_environment_overview": "presents the tasks, environments, datasets or robots used in the work",
    "hardware_system": "presents a physical device, sensor, robot hardware or system setup",
}
LAYOUTS = {
    "single_hero_image": "one large main image or scene",
    "grid_montage": "a grid or collage of many similar images",
    "left_to_right_flow": "a horizontal flow of steps connected by arrows",
    "multi_panel_abc": "several distinct sub-panels, often labeled (a), (b), (c)",
    "hub_and_spoke": "a central element with surrounding elements around it",
    "side_by_side_comparison": "two or a few columns contrasted against each other",
    "temporal_sequence": "a filmstrip/sequence of frames over time",
}
ELEMENTS = {
    "real_photo": "photographs of real robots, people, objects or scenes",
    "simulation_render": "screenshots from a physics simulator",
    "3d_render": "high-quality 3D renderings of shapes, characters or scenes",
    "diagram_icons": "schematic boxes, arrows, icons",
    "chart_plot": "quantitative plots or bar charts",
    "video_frames": "consecutive frames from a video",
    "text_blocks": "substantial text such as prompts, instructions, equations",
}

PROMPT = """You are an expert in scientific figure design. Below is the first figure of a research paper.
Paper title: {title}
Figure caption: {caption}

Answer in JSON.

figure_role — the PRIMARY purpose of the figure. Choose carefully; many first figures are NOT teasers:
{roles}
secondary_role — another purpose it clearly also serves, or "none".

layout — overall composition:
{layouts}

visual_elements — ALL kinds of visual content present (no duplicates):
{elements}

background — "light", "dark" or "mixed".
shows_efficiency_number — true only if the figure itself prints speed / latency / FPS / Hz / memory / FLOPs / parameter-count numbers or an explicit speed-up (e.g. "5x faster").
description — one concrete sentence (under 40 words) on what is shown and how it is arranged.
design_takeaways — 2-3 specific, non-generic observations about the visual design (color use, hierarchy, how the key message is emphasized), each under 25 words. Avoid vague phrases like "clean layout".

Write everything in English."""


def _fmt(d: dict) -> str:
    return "\n".join(f"  - {k}: {v}" for k, v in d.items())


SCHEMA = {
    "type": "object",
    "properties": {
        "figure_role": {"type": "string", "enum": list(ROLES)},
        "secondary_role": {"type": "string", "enum": list(ROLES) + ["none"]},
        "layout": {"type": "string", "enum": list(LAYOUTS)},
        "visual_elements": {"type": "array", "items": {"type": "string", "enum": list(ELEMENTS)},
                            "minItems": 1, "maxItems": 4},
        "background": {"type": "string", "enum": ["light", "dark", "mixed"]},
        "shows_efficiency_number": {"type": "boolean"},
        "description": {"type": "string", "maxLength": 320},
        "design_takeaways": {"type": "array", "items": {"type": "string", "maxLength": 220},
                             "minItems": 2, "maxItems": 3},
    },
    "required": ["figure_role", "secondary_role", "layout", "visual_elements", "background",
                 "shows_efficiency_number", "description", "design_takeaways"],
}


def _encode(path: Path) -> str:
    im = Image.open(path).convert("RGB")
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def _clean(tags: dict) -> dict:
    """去重多选字段（小模型常重复同一个值）；secondary 与 primary 相同则置 none。"""
    tags["visual_elements"] = list(dict.fromkeys(tags.get("visual_elements", [])))
    tags["design_takeaways"] = list(dict.fromkeys(tags.get("design_takeaways", [])))
    if tags.get("secondary_role") == tags.get("figure_role"):
        tags["secondary_role"] = "none"
    return tags


def tag_one(fig: dict, url: str) -> dict:
    prompt = PROMPT.format(title=fig["title"], caption=(fig.get("caption") or "")[:600],
                           roles=_fmt(ROLES), layouts=_fmt(LAYOUTS), elements=_fmt(ELEMENTS))
    body = {
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _encode(DATA / fig["image"])}},
            {"type": "text", "text": prompt},
        ]}],
        "temperature": 0.1,
        "max_tokens": 450,
        "response_format": {"type": "json_object", "schema": SCHEMA},
    }
    r = requests.post(f"{url}/v1/chat/completions", json=body, timeout=1800)
    r.raise_for_status()
    return _clean(json.loads(r.json()["choices"][0]["message"]["content"]))


def run(keys: list[str] | None = None, limit: int | None = None, only: list[tuple] | None = None,
        out: Path = TAGS, url: str = "http://127.0.0.1:8080", model: str = "") -> None:
    figs = [f for f in read_jsonl(FIGURES_INDEX) if f.get("status") == "ok"
            and (not keys or f["key"] in keys) and (not only or (f["key"], f["pid"]) in only)]
    done = {(t["key"], t["pid"]) for t in read_jsonl(out) if t.get("prompt_version") == PROMPT_VERSION}
    todo = [f for f in figs if (f["key"], f["pid"]) not in done][:limit]
    print(f"[tag] {len(todo)} to tag ({len(done)} done) -> {out}", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    fails = 0
    for i, f in enumerate(todo, 1):
        t0 = time.time()
        try:
            tags = tag_one(f, url)
            fails = 0
        except Exception as e:  # noqa: BLE001 单张失败不影响整体，下次续跑会重试
            print(f"  fail {f['key']}/{f['pid']}: {str(e)[:120]}", flush=True)
            fails += 1
            if fails >= 3:  # 连续失败多半是模型服务挂了：退出，由 run_tagging.sh 重启服务后续跑
                raise SystemExit("[tag] 3 consecutive failures, stopping")
            continue
        row = dict(key=f["key"], pid=f["pid"], prompt_version=PROMPT_VERSION, model=model,
                   secs=round(time.time() - t0, 1), **tags)
        with open(out, "a") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"  [{i}/{len(todo)}] {f['key']}/{f['pid']} {row['secs']}s "
              f"{tags['figure_role']} | {tags['layout']}", flush=True)
