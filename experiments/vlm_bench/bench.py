"""本地小视觉模型打标签测试。

前提：llama-server 已在 127.0.0.1:8080 加载好模型（见 run.sh）。
用法：python bench.py <模型名> [--max-side 768]
输出：results/<模型名>_<max-side>.jsonl（每张图的标签 + 耗时）
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import sys
import time
from pathlib import Path

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "results"

# 测试样本：风格尽量多样（机器人 pipeline / 拼图 / 效率图，SIGGRAPH 渲染 / 几何）
SAMPLES = [
    ("corl2025", "black25a"),     # π0.5：多面板 pipeline + 照片
    ("corl2024", "kim25a"),       # 手术机器人：照片网格 + 设置对比
    ("corl2024", "sanghvi25a"),   # 闭环示意 + 圆形照片
    ("corl2024", "wang25a"),      # Equivariant Diffusion Policy：去噪/旋转示意
    ("rss2025", "p012"),          # FAST：高效动作 token 化（效率方向）
    ("corl2025", "bendikas25a"),  # Oat-VLA vs OpenVLA 对比（效率方向）
    ("sig2025", "3730851"),       # TetWeave：几何结果 + 曲线
    ("sig2025", "3730930"),       # UniRig：大幅 3D 渲染展示
]

ROLES = ["teaser_concept", "pipeline_framework", "architecture", "results_showcase",
         "comparison_vs_baseline", "performance_plot", "task_environment_overview",
         "hardware_system", "taxonomy_overview"]
LAYOUTS = ["single_hero_image", "grid_montage", "left_to_right_flow", "multi_panel_abc",
           "hub_and_spoke", "side_by_side_comparison", "temporal_sequence", "mixed"]
ELEMENTS = ["real_robot_photo", "simulation_render", "3d_render", "diagram_icons",
            "chart_plot", "text_heavy", "video_frames", "human_in_scene"]
TOPICS = ["manipulation", "locomotion", "navigation", "vla_foundation_model", "sim2real",
          "dexterous_hand", "humanoid", "perception_3d", "safety", "hri", "efficiency",
          "graphics_rendering", "geometry_processing", "animation_motion", "generative_model", "other"]

SCHEMA = {
    "type": "object",
    "properties": {
        "figure_role": {"type": "string", "enum": ROLES},
        "layout": {"type": "string", "enum": LAYOUTS},
        "visual_elements": {"type": "array", "items": {"type": "string", "enum": ELEMENTS}, "minItems": 1, "maxItems": 4},
        "topics": {"type": "array", "items": {"type": "string", "enum": TOPICS}, "minItems": 1, "maxItems": 3},
        "background": {"type": "string", "enum": ["light", "dark", "mixed"]},
        "shows_efficiency_number": {"type": "boolean"},
        "aesthetic_score": {"type": "integer", "minimum": 1, "maximum": 5},
        "description": {"type": "string", "maxLength": 200},
        "design_takeaways": {"type": "array", "items": {"type": "string", "maxLength": 120}, "minItems": 2, "maxItems": 3},
    },
    "required": ["figure_role", "layout", "visual_elements", "topics", "background",
                 "shows_efficiency_number", "aesthetic_score", "description", "design_takeaways"],
}

PROMPT = """You are an expert in scientific figure design. This is Figure 1 (the main/teaser figure) of a research paper.
Paper title: {title}
Figure caption: {caption}

Classify the figure and answer in JSON:
- figure_role: the main purpose of the figure
- layout: overall composition
- visual_elements: all kinds of visual content present
- topics: research topics shown
- background: overall background tone
- shows_efficiency_number: true if the figure itself shows speed/latency/FPS/memory/compute numbers or speed-up claims
- aesthetic_score: 1 (poor) to 5 (excellent, top-venue quality) for visual design quality
- description: one sentence describing what the figure shows
- design_takeaways: 2-3 short notes on what makes the design effective or weak"""


def encode(path: Path, max_side: int) -> str:
    im = Image.open(path).convert("RGB")
    im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--max-side", type=int, default=768)
    ap.add_argument("--port", type=int, default=8080)
    a = ap.parse_args()

    index = {(r["key"], r["pid"]): r for r in map(json.loads, open(ROOT / "data/meta/figures.jsonl"))}
    OUT.mkdir(exist_ok=True)
    out = OUT / f"{a.model}_{a.max_side}.jsonl"
    with open(out, "w") as f:
        for key, pid in SAMPLES:
            r = index[(key, pid)]
            body = {
                "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {
                        "url": "data:image/jpeg;base64," + encode(ROOT / "data" / r["image"], a.max_side)}},
                    {"type": "text", "text": PROMPT.format(title=r["title"], caption=r.get("caption", "")[:600])},
                ]}],
                "temperature": 0.1,
                "max_tokens": 400,
                "response_format": {"type": "json_object", "schema": SCHEMA},
            }
            t0 = time.time()
            resp = requests.post(f"http://127.0.0.1:{a.port}/v1/chat/completions", json=body, timeout=1800)
            resp.raise_for_status()
            j = resp.json()
            secs = time.time() - t0
            try:
                tags = json.loads(j["choices"][0]["message"]["content"])
            except json.JSONDecodeError:
                tags = {"raw": j["choices"][0]["message"]["content"]}
            t = j.get("timings", {})
            row = dict(key=key, pid=pid, title=r["title"], secs=round(secs, 1),
                       prompt_tokens=j.get("usage", {}).get("prompt_tokens"),
                       prompt_tps=round(t.get("prompt_per_second", 0), 1),
                       gen_tps=round(t.get("predicted_per_second", 0), 1), tags=tags)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{pid:12s} {secs:6.1f}s  prompt={row['prompt_tokens']} "
                  f"({row['prompt_tps']} tok/s) gen={row['gen_tps']} tok/s  "
                  f"{tags.get('figure_role')} | {tags.get('layout')} | score={tags.get('aesthetic_score')}",
                  file=sys.stderr)
    print(f"-> {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
