"""第 5 步：生成静态浏览站 site/index.html（图库，数据内嵌）与 site/about.html（关于）。

模板：robofig/templates/{gallery,about}.html；站点名、仓库地址、联系方式：config/site.yaml。
图库支持中英文切换（标签名见 LABELS）、可分享链接（筛选条件与放大的图写在网址 # 后）、投票（需 scripts/serve.py）。

图片：列表用 data/thumbs/ 的 480/720px WebP（srcset 按屏幕选），放大用 1600px WebP，另附原图 PNG 链接；
缩略图缺失（未运行 thumbs）时回退为原图。

合并三份数据：figures.jsonl（抽图）+ topics.jsonl（文字主题）+ tags.jsonl（看图标签，可能尚未跑完）。
打标签进行中时，重新运行 `python -m robofig gallery` 即可把新标签加进网页。
"""
from __future__ import annotations

import html
import json
from collections import Counter
from pathlib import Path

import yaml

from .common import DATA, FIGURES_INDEX, META, ROOT, SITE, read_jsonl
from .thumbs import SIZES, thumb_rel

KEEP = ["key", "pid", "venue", "year", "title", "authors", "caption", "image",
        "page_url", "pdf_url", "width", "height"]
TAG_KEEP = ["figure_role", "secondary_role", "layout", "visual_elements", "background",
            "shows_efficiency_number", "description", "design_takeaways"]

# 标签显示名（中 / 英），筛选器与详情里用
LABELS = {
    "teaser_concept": {"zh": "概念 / Teaser", "en": "Concept / teaser"},
    "pipeline_framework": {"zh": "Pipeline / 框架", "en": "Pipeline / framework"},
    "architecture": {"zh": "网络结构", "en": "Architecture"},
    "results_showcase": {"zh": "结果展示", "en": "Results showcase"},
    "comparison_vs_baseline": {"zh": "与基线对比", "en": "Comparison vs. baseline"},
    "performance_plot": {"zh": "性能图表", "en": "Performance plot"},
    "task_environment_overview": {"zh": "任务 / 环境总览", "en": "Tasks / environments"},
    "hardware_system": {"zh": "硬件 / 系统", "en": "Hardware / system"},
    "single_hero_image": {"zh": "单张主视觉", "en": "Single hero image"},
    "grid_montage": {"zh": "网格拼图", "en": "Grid montage"},
    "left_to_right_flow": {"zh": "左→右流程", "en": "Left-to-right flow"},
    "multi_panel_abc": {"zh": "(a)(b)(c) 多面板", "en": "Multi-panel (a)(b)(c)"},
    "hub_and_spoke": {"zh": "中心辐射", "en": "Hub and spoke"},
    "side_by_side_comparison": {"zh": "左右对比", "en": "Side-by-side"},
    "temporal_sequence": {"zh": "时间序列帧", "en": "Temporal sequence"},
    "real_photo": {"zh": "真实照片", "en": "Real photo"},
    "simulation_render": {"zh": "仿真截图", "en": "Simulation"},
    "3d_render": {"zh": "3D 渲染", "en": "3D render"},
    "diagram_icons": {"zh": "示意 / 图标", "en": "Diagram / icons"},
    "chart_plot": {"zh": "数据图表", "en": "Chart / plot"},
    "video_frames": {"zh": "视频帧", "en": "Video frames"},
    "text_blocks": {"zh": "大段文字", "en": "Text blocks"},
    "light": {"zh": "浅底", "en": "Light"},
    "dark": {"zh": "深底", "en": "Dark"},
    "mixed": {"zh": "混合", "en": "Mixed"},
    "manipulation": {"zh": "操作", "en": "Manipulation"},
    "dexterous_hand": {"zh": "灵巧手", "en": "Dexterous hand"},
    "locomotion": {"zh": "足式运动", "en": "Locomotion"},
    "humanoid": {"zh": "人形", "en": "Humanoid"},
    "navigation": {"zh": "导航", "en": "Navigation"},
    "aerial": {"zh": "飞行器", "en": "Aerial"},
    "autonomous_driving": {"zh": "自动驾驶", "en": "Autonomous driving"},
    "vla_foundation_model": {"zh": "VLA / 基础模型", "en": "VLA / foundation model"},
    "imitation_learning": {"zh": "模仿学习", "en": "Imitation learning"},
    "reinforcement_learning": {"zh": "强化学习", "en": "Reinforcement learning"},
    "sim2real": {"zh": "Sim2Real", "en": "Sim2Real"},
    "world_model": {"zh": "世界模型", "en": "World model"},
    "planning_control": {"zh": "规划 / 控制", "en": "Planning / control"},
    "tactile": {"zh": "触觉", "en": "Tactile"},
    "safety": {"zh": "安全", "en": "Safety"},
    "hri": {"zh": "人机交互", "en": "HRI"},
    "efficiency": {"zh": "⚡ 效率", "en": "⚡ Efficiency"},
    "perception_3d": {"zh": "3D 感知", "en": "3D perception"},
    "generative_model": {"zh": "生成模型", "en": "Generative model"},
    "rendering": {"zh": "渲染", "en": "Rendering"},
    "geometry_processing": {"zh": "几何处理", "en": "Geometry processing"},
    "animation_motion": {"zh": "动画 / 动作", "en": "Animation / motion"},
    "physics_simulation": {"zh": "物理仿真", "en": "Physics simulation"},
}

def _add_thumbs(row: dict) -> None:
    """有缩略图时填 thumb / srcset / big（路径相对 data/）；srcset 用图片实际宽度（小图不放大）。"""
    paths = {w: thumb_rel(row["key"], row["pid"], w) for w in SIZES}
    if not all((DATA / p).exists() for p in paths.values()):
        return
    src = {}
    for w in (480, 720):
        src.setdefault(min(w, row["width"] or w), paths[w])
    row["srcset"] = ", ".join(f"../data/{p} {w}w" for w, p in src.items())
    row["thumb"], row["big"] = paths[720], paths[1600]


TEMPLATES = Path(__file__).parent / "templates"


def _fill(tmpl: Path, cfg: dict, extra: dict) -> str:
    e = html.escape
    name, repo = e(cfg.get("name") or "RoboFig"), e(cfg.get("repo_url") or "")
    out = tmpl.read_text()
    for k, v in {**extra,
                 "__REPO_LINK__": f'<a href="{repo}" target="_blank" rel="noopener">GitHub ★</a>' if repo else "",
                 "__REPO_NAV__": f'<a href="{repo}" target="_blank" rel="noopener">GitHub ★</a>' if repo else "",
                 "__NAME__": name}.items():
        out = out.replace(k, v)
    return out


def _about_parts(rows: list[dict], cfg: dict) -> dict:
    e = html.escape
    repo, mail = e(cfg.get("repo_url") or ""), e(cfg.get("contact") or "")
    by = Counter(f"{r['venue']} {r['year']}" for r in rows)
    table = lambda h1, h2: (f"<table><tr><th>{h1}</th><th>{h2}</th></tr>"  # noqa: E731
                            + "".join(f"<tr><td>{e(v)}</td><td>{n}</td></tr>" for v, n in sorted(by.items()))
                            + f"<tr><td><b>{'合计' if h1 == '会议' else 'Total'}</b></td><td><b>{len(rows)}</b></td></tr></table>")
    issue = f'<a href="{repo}/issues" target="_blank" rel="noopener">GitHub Issues</a>' if repo else ""
    email = f'<a href="mailto:{mail}">{mail}</a>' if mail else ""
    zh = "通过" + "或".join(x for x in (f"在 {issue} 提交" if issue else "", f"发邮件至 {email}" if email else "") if x) \
        if (issue or email) else "联系站点维护者"
    en = " or ".join(x for x in (f"open an issue on {issue}" if issue else "", f"email {email}" if email else "") if x) \
        if (issue or email) else "contact the site maintainer"
    oss_zh = (f'<h2>开源</h2><p>代码（抽图、打标签、建站）全部开源：<a href="{repo}" target="_blank" rel="noopener">{repo}</a>。'
              '觉得有用欢迎点个 ★ Star，也欢迎提 Issue 推荐论文或反馈问题。</p>') if repo else ""
    oss_en = (f'<h2>Open source</h2><p>All code (figure extraction, tagging, website) is open source at '
              f'<a href="{repo}" target="_blank" rel="noopener">{repo}</a>. If you find it useful, please give it a ★ star; '
              'issues suggesting papers or reporting problems are welcome.</p>') if repo else ""
    return {"__STATS_ZH__": table("会议", "图数"), "__STATS_EN__": table("Venue", "Figures"),
            "__CONTACT_ZH__": zh, "__CONTACT_EN__": en, "__OSS_ZH__": oss_zh, "__OSS_EN__": oss_en}


def run() -> None:
    topics = {(r["key"], r["pid"]): r.get("topics", []) for r in read_jsonl(META / "topics.jsonl")}
    tags = {}
    for t in read_jsonl(META / "tags.jsonl"):  # 同一张图多次标注时取最后一次
        tags[(t["key"], t["pid"])] = t
    rows = []
    for r in read_jsonl(FIGURES_INDEX):
        if r.get("status") != "ok" or r.get("rejected"):
            continue
        row = {k: r.get(k) for k in KEEP}
        row["topics"] = topics.get((r["key"], r["pid"]), [])
        _add_thumbs(row)
        t = tags.get((r["key"], r["pid"]))
        if t:
            row.update({k: t.get(k) for k in TAG_KEEP})
        rows.append(row)
    SITE.mkdir(parents=True, exist_ok=True)
    cfg = yaml.safe_load((ROOT / "config" / "site.yaml").read_text()) or {}
    data = json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")
    labels = json.dumps(LABELS, ensure_ascii=False)
    (SITE / "index.html").write_text(_fill(TEMPLATES / "gallery.html", cfg, {"__DATA__": data, "__LABELS__": labels}))
    (SITE / "about.html").write_text(_fill(TEMPLATES / "about.html", cfg, _about_parts(rows, cfg)))
    print(f"[gallery] {len(rows)} figures ({sum(1 for x in rows if x.get('figure_role'))} tagged) "
          f"-> {SITE / 'index.html'}, about.html")
