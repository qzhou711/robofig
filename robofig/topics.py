"""研究主题：用文字（标题 + PDF 首页摘要 + 图注）做多标签分类 -> data/meta/topics.jsonl

规则：某主题的关键词在标题中出现，或在摘要+图注中出现 ≥2 次，则打上该主题。
关键词规则透明、可逐条调整；本地小视觉模型看图判断主题效果很差（见 experiments/vlm_bench/NOTES.md）。
"""
from __future__ import annotations

import re

import pymupdf

from .common import FIGURES_INDEX, META, load_venues, papers_path, pdf_path, read_jsonl, write_jsonl

TOPICS_PATH = META / "topics.jsonl"

# 效率：弱词很常见（efficient），只在标题里算数；摘要里至少要有一个强词
EFF_STRONG = (r"real-time|latency|speed-?up|faster|lightweight|\bcompress(ion|ed|ing)?\b|quantiz|distill|pruning|"
              r"inference (?:time|speed)|\bflops\b|on-device|edge devices?|throughput|"
              r"\d+(?:\.\d+)?\s*(?:x|×)\s*(?:faster|speed|fewer|less|smaller)")
EFF_WEAK = r"efficien|low-cost|fast\b"

TOPIC_RULES: dict[str, str] = {
    # 机器人
    "manipulation": r"manipulat|grasp|pick[- ]and[- ]place|bimanual|tabletop|articulated object",
    "dexterous_hand": r"dexterous|in-hand|multi-finger|robotic hand",
    "locomotion": r"locomotion|legged|quadruped|gait|parkour|walking",
    "humanoid": r"humanoid",
    "navigation": r"navigat|\bslam\b|exploration|path planning|mapping",
    "aerial": r"drone|quadrotor|\buav\b|aerial",
    "autonomous_driving": r"autonomous driving|self-driving|vehicle|traffic",
    "vla_foundation_model": r"vision-language-action|\bvla\b|foundation model|large language model|\bllms?\b|\bvlms?\b|vision-language",
    "imitation_learning": r"imitation learning|behavior cloning|demonstrations?|teleoperat",
    "reinforcement_learning": r"reinforcement learning|\brl\b|reward",
    "sim2real": r"sim-to-real|sim2real|simulation-to-real|domain randomization|real-to-sim",
    "world_model": r"world model|video prediction|dynamics model",
    "planning_control": r"model predictive|\bmpc\b|trajectory optimization|motion planning|whole-body control|controller",
    "tactile": r"tactile|haptic|touch sensing",
    "safety": r"\bsafety\b|\bsafe\b|reachability|collision avoidance|control barrier",
    "hri": r"human-robot|human robot interaction|assistive|shared autonomy",
    # 效率（重点方向）
    "efficiency": EFF_WEAK + "|" + EFF_STRONG,  # 另有专门规则，见 classify()
    # 视觉 / 图形
    "perception_3d": r"point clouds?|depth|pose estimation|3d reconstruction|gaussian splatting|\bnerf\b|scene understanding",
    "generative_model": r"diffusion|generative|flow matching|\bgan\b|text-to-(image|video|3d)",
    "rendering": r"rendering|path tracing|light transport|radiance|material|brdf",
    "geometry_processing": r"\bmesh(es|ing)?\b|geometry processing|surface|parameteriz|tetrahedral|cad\b",
    "animation_motion": r"animation|character|motion (generation|capture|retarget)|rigging|avatar",
    "physics_simulation": r"fluid|cloth|elastic|soft body|deformable|contact simulation|physics-based",
}
COMPILED = {k: re.compile(v, re.IGNORECASE) for k, v in TOPIC_RULES.items()}
_EFF_STRONG_RX = re.compile(EFF_STRONG, re.IGNORECASE)

_ABS_START = re.compile(r"\babstract\b[\s.:—–-]*", re.IGNORECASE)
_ABS_END = re.compile(r"\n\s*(keywords|index terms|ccs concepts|1\s*\.?\s*introduction|i\.\s*introduction)",
                      re.IGNORECASE)


def first_page_abstract(pdf: str) -> str:
    """从 PDF 首页粗取摘要；找不到 Abstract 字样则取首页前 1500 字。"""
    try:
        with pymupdf.open(pdf) as doc:
            text = doc[0].get_text()
    except Exception:  # noqa: BLE001
        return ""
    m = _ABS_START.search(text)
    if m:
        text = text[m.end():]
    e = _ABS_END.search(text)
    if e:
        text = text[:e.start()]
    return " ".join(text.split())[:2000]


def classify(title: str, abstract: str, caption: str) -> list[str]:
    body = f"{abstract} {caption}"
    out = []
    for topic, rx in COMPILED.items():
        if topic == "efficiency":
            hit = rx.search(title) or (_EFF_STRONG_RX.search(body) and len(rx.findall(body)) >= 2)
        else:
            hit = rx.search(title) or len(rx.findall(body)) >= 2
        if hit:
            out.append(topic)
    return out


def run(keys: list[str] | None = None) -> None:
    figs = {(f["key"], f["pid"]): f for f in read_jsonl(FIGURES_INDEX)}
    old = {(r["key"], r["pid"]): r for r in read_jsonl(TOPICS_PATH)}
    for key in load_venues():
        if keys and key not in keys:
            continue
        n = 0
        for p in read_jsonl(papers_path(key)):
            pdf = pdf_path(key, p["pid"])
            if not pdf.exists():
                continue
            prev = old.get((key, p["pid"]))
            abstract = prev["abstract"] if prev and prev.get("abstract") else first_page_abstract(str(pdf))
            caption = (figs.get((key, p["pid"])) or {}).get("caption") or ""
            old[(key, p["pid"])] = dict(key=key, pid=p["pid"], abstract=abstract,
                                        topics=classify(p["title"], abstract, caption))
            n += 1
        print(f"[topics] {key}: {n} papers")
    write_jsonl(TOPICS_PATH, sorted(old.values(), key=lambda r: (r["key"], r["pid"])))
