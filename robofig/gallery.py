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
import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path

import yaml

from .common import DATA, FIGURES_INDEX, META, ROOT, SITE, read_jsonl
from .thumbs import SIZES, thumb_rel

KEEP = ["key", "pid", "venue", "year", "title", "authors", "caption", "image",
        "page_url", "pdf_url", "width", "height"]
DETAIL_KEYS = ("score_reasons", "caption", "description", "description_zh", "design_takeaways", "design_takeaways_zh")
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


GH_ICON = ('<svg viewBox="0 0 16 16" width="18" height="18" aria-hidden="true" fill="currentColor"><path d="M8 0C3.58 0 0 '
           '3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94'
           '-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-'
           '3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53'
           '-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07'
           '-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>')
FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Cdefs%3E%3ClinearGradient "
           "id='g' x1='0' y1='0' x2='1' y2='1'%3E%3Cstop offset='0' stop-color='%232f7bf0'/%3E%3Cstop offset='.55' "
           "stop-color='%23a24bdf'/%3E%3Cstop offset='1' stop-color='%23f2704a'/%3E%3C/linearGradient%3E%3C/defs%3E"
           "%3Crect width='64' height='64' rx='14' fill='url(%23g)'/%3E%3Cpath d='M22 48V16h22v7H30v6h12v7H30v12z' "
           "fill='white'/%3E%3C/svg%3E")
OG_SRC = ROOT / "docs" / "images" / "social-preview.jpg"


def _head(cfg: dict) -> str:
    """favicon + 分享卡片（Open Graph / Twitter）。"""
    e, url = html.escape, (cfg.get("url") or "").rstrip("/")
    name = e(cfg.get("name") or "RoboFig")
    desc = "Learn from the best Figure 1s in robotics · 机器人顶会论文主图库，可按主题、版式、视觉元素筛选"
    out = [f'<link rel="icon" href="{FAVICON}">', '<meta name="theme-color" content="#f6f6f4">',
           f'<meta name="description" content="{e(desc)}">', '<meta property="og:type" content="website">',
           f'<meta property="og:title" content="{name} · Robotics Paper Figure Gallery">',
           f'<meta property="og:description" content="{e(desc)}">', '<meta name="twitter:card" content="summary_large_image">']
    if url:
        out += [f'<meta property="og:url" content="{e(url)}/site/">',
                f'<meta property="og:image" content="{e(url)}/site/og.jpg">',
                '<meta property="og:image:width" content="1280"><meta property="og:image:height" content="640">']
    return "\n".join(out)


def _fill(tmpl: Path, cfg: dict, extra: dict) -> str:
    e = html.escape
    name, repo = e(cfg.get("name") or "RoboFig"), e(cfg.get("repo_url") or "")
    out = tmpl.read_text()
    for k, v in {**extra,
                 "__REPO_LINK__": f'<a class="gh" href="{repo}" target="_blank" rel="noopener" title="GitHub" aria-label="GitHub">{GH_ICON}</a>' if repo else "",
                 "__REPO_NAV__": f'<a class="gh" href="{repo}" target="_blank" rel="noopener">{GH_ICON} GitHub</a>' if repo else "",
                 "__HEAD__": _head(cfg),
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


def _picks_latest() -> str:
    from .picks import published
    p = published()
    return p[0]["week"] if p else ""


def _picks_parts(rows: list[dict]) -> tuple[str, str]:
    """精选页：各期从新到旧。"""
    from .picks import plain_title, published, week_range
    e, by = html.escape, {f"{r['key']}/{r['pid']}": r for r in rows}
    out = []
    for iss in published():
        mon, sun = week_range(iss["week"])
        cards = []
        for p in iss["picks"]:
            r = by.get(p["id"])
            if not r:
                continue
            img = f"../data/{e(r.get('thumb') or r['image'])}"
            cards.append(
                f'<a class="pick" href="./#fig={e(p["id"])}"><div class="im"><img loading="lazy" src="{img}" alt=""></div>'
                f'<div class="tx"><span class="chip">{e(r["venue"])} {r["year"]}</span>'
                f'<div class="t">{e(plain_title(r["title"]))}</div>'
                f'<div class="c"><span class="zh">{e(p.get("zh") or p.get("en", ""))}</span>'
                f'<span class="en">{e(p.get("en") or p.get("zh", ""))}</span></div></div></a>')
        intro = "".join(f'<p class="intro {lang}">{e(iss.get("intro_" + lang, ""))}</p>'
                        for lang in ("zh", "en") if iss.get("intro_" + lang))
        out.append(
            f'<section class="issue" id="{e(iss["week"])}"><h2><span class="zh">{e(iss.get("title_zh") or "")}</span>'
            f'<span class="en">{e(iss.get("title_en") or "")}</span></h2>'
            f'<div class="when">{mon:%Y.%m.%d} – {sun:%m.%d}</div>{intro}<div class="grid">{"".join(cards)}</div></section>')
    if not out:
        out = ['<p class="empty"><span class="zh">第一期即将发布。</span><span class="en">The first issue is coming soon.</span></p>']
    return "\n".join(out), (published()[0]["week"] if published() else "")


def load_rows() -> list[dict]:
    """所有可展示的图（含缩略图路径、主题与标签）。"""
    topics = {(r["key"], r["pid"]): r.get("topics", []) for r in read_jsonl(META / "topics.jsonl")}
    tags = {}
    for t in read_jsonl(META / "tags.jsonl"):  # 同一张图多次标注时取最后一次
        tags[(t["key"], t["pid"])] = t
    from .translate import load_zh, src_hash
    zh = load_zh()
    from . import score
    scores = {(x["key"], x["pid"]): x for x in read_jsonl(score.SCORES) if x.get("score_version") == score.SCORE_VERSION}
    cites = json.loads((META / "cites.json").read_text()) if (META / "cites.json").exists() else {}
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
            z = zh.get((r["key"], r["pid"]))  # 中文译文：只用和当前英文原文对应的那份
            if z and z.get("src") == src_hash(t.get("description"), t.get("design_takeaways") or []):
                row["description_zh"], row["design_takeaways_zh"] = z["description_zh"], z["design_takeaways_zh"]
        sc = scores.get((r["key"], r["pid"]))
        rec = score.recommend(t, sc)
        if rec is not None:
            row["rec"] = rec
            row["sc"] = [sc[k] for k in score.DIMS]  # 顺序同 score.DIMS
            row["score_reasons"] = [sc["reasons"][k] for k in score.DIMS]
        c = cites.get(f"{r['key']}/{r['pid']}")
        if c is not None:
            row["cites"] = c["cites"]
        row["o"] = len(rows)  # 原始顺序（按会议），"按会议"排序用
        rows.append(row)
    rows.sort(key=lambda x: -(x.get("rec") if x.get("rec") is not None else -1))  # 默认按推荐分
    return rows


def run() -> None:
    rows = load_rows()
    SITE.mkdir(parents=True, exist_ok=True)
    cfg = yaml.safe_load((ROOT / "config" / "site.yaml").read_text()) or {}
    # 图注 / 描述 / 设计要点占数据的大头：拆到 details.json，页面先出卡片再异步加载
    lean, details = [], {}
    for r in rows:
        det = {k: r[k] for k in DETAIL_KEYS if r.get(k)}
        lean.append({k: v for k, v in r.items() if k not in DETAIL_KEYS})
        details[f"{r['key']}/{r['pid']}"] = det
    det_bytes = json.dumps(details, ensure_ascii=False, separators=(",", ":")).encode()
    (SITE / "details.json").write_bytes(det_bytes)
    det_url = "details.json?v=" + hashlib.sha1(det_bytes).hexdigest()[:10]
    data = json.dumps(lean, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    labels = json.dumps(LABELS, ensure_ascii=False)
    if OG_SRC.exists():
        shutil.copyfile(OG_SRC, SITE / "og.jpg")
    (SITE / "index.html").write_text(_fill(TEMPLATES / "gallery.html", cfg, {"__DATA__": data, "__LABELS__": labels, "__DETAILS__": det_url,
                                                                         "__PICKS_LATEST__": _picks_latest()}))
    (SITE / "about.html").write_text(_fill(TEMPLATES / "about.html", cfg, _about_parts(rows, cfg)))
    issues_html, latest = _picks_parts(rows)
    (SITE / "picks.html").write_text(_fill(TEMPLATES / "picks.html", cfg, {"__ISSUES__": issues_html, "__LATEST__": latest}))
    print(f"[gallery] {len(rows)} figures ({sum(1 for x in rows if x.get('figure_role'))} tagged) "
          f"-> {SITE / 'index.html'}, about.html")
