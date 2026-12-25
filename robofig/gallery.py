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
import re
import json
import urllib.parse
import shutil
from collections import Counter
from pathlib import Path

import yaml

from .common import DATA, FIGURES_INDEX, META, ROOT, SITE, read_jsonl
from .thumbs import SIZES, thumb_rel

KEEP = ["key", "pid", "venue", "year", "title", "authors", "caption", "image",
        "page_url", "pdf_url", "width", "height"]
DETAIL_KEYS = ("score_reasons", "caption", "description", "description_zh", "design_takeaways", "design_takeaways_zh", "tldr", "tldr_zh")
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
# 字体放在本站（不连 Google Fonts，国内打开不卡）：标题、论文题目用 Roboto Serif，中文标题用思源宋体子集，正文英文 Inter。均为 OFL 授权
FONTS = Path(__file__).parent / "static" / "fonts"
CJK_HEAD = "noto-serif-sc-head.woff2"  # 只含标题里出现的中文字；字表在同名 .txt
CJK_SRC = DATA / "fonts" / "NotoSerifSC-Bold.ttf"  # 完整字体，不进仓库；有它（且装了 fonttools、brotli）就按新标题补字
_CJK = re.compile(r"[\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef]")


GH_ICON = ('<svg viewBox="0 0 16 16" width="18" height="18" aria-hidden="true" fill="currentColor"><path d="M8 0C3.58 0 0 '
           '3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94'
           '-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-'
           '3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53'
           '-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07'
           '-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>')
LOGO_SVG = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64' role='img' aria-label='RoboFig'><defs><linearGradient "
            "id='rfg' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='#2f7bf0'/><stop offset='.55' stop-color='#a24bdf'/>"
            "<stop offset='1' stop-color='#f2704a'/></linearGradient></defs><rect width='64' height='64' rx='14' fill='url(#rfg)'/>"
            "<rect x='10' y='10' width='44' height='44' rx='7' fill='#fff' fill-opacity='.16'/>"
            "<g fill='none' stroke='#fff' stroke-width='4.2' stroke-linecap='round' stroke-linejoin='round'>"
            "<path d='M16 50h18M25 50V41L33 27L46 31M44 25.5l5 4.5-3 6'/></g>"
            "<circle cx='25' cy='41' r='3.4' fill='#fff'/><circle cx='33' cy='27' r='3.4' fill='#fff'/>"
            "<path d='M44 12l1.6 4.4L50 18l-4.4 1.6L44 24l-1.6-4.4L38 18l4.4-1.6z' fill='#fff'/></svg>")  # 机械臂 + 闪光
FAVICON = "data:image/svg+xml," + urllib.parse.quote(LOGO_SVG, safe=" =:/'")
# GitHub Star 按钮：网站无法替用户点 Star（GitHub 不允许），按钮直达仓库页并显示实时 Star 数
STAR_CSS = (".star{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border:1px solid #d9d9d3;border-radius:8px;"
            "background:#fff;color:#1c1c1c!important;text-decoration:none!important;font-size:13px;font-weight:600;line-height:20px}"
            ".star:hover{border-color:#e3b341;background:#fffbea}.star svg{width:15px;height:15px}"
            ".star b{font-weight:600;padding-left:7px;border-left:1px solid #e3e3de;color:#555}")
# 先显示上次的数字，再向本站 /api/stars 要最新值（服务器缓存 5 分钟）；本站接口不可用时再直连 GitHub
STAR_JS = """<script>addEventListener('DOMContentLoaded',()=>{const els=document.querySelectorAll('.star b');if(!els.length)return;
const show=n=>els.forEach(e=>{e.textContent=n>=1000?(n/1000).toFixed(1)+'k':n;e.hidden=false});
const c=JSON.parse(localStorage.getItem('gh_stars')||'null');if(c)show(c.n);
const save=n=>{if(n!=null){localStorage.setItem('gh_stars',JSON.stringify({t:Date.now(),n}));show(n)}};
fetch('/api/stars',{cache:'no-store'}).then(r=>r.ok?r.json():Promise.reject()).then(j=>{if(j.stars==null)throw 0;save(j.stars)})
.catch(()=>fetch('https://api.github.com/repos/__REPO_PATH__').then(r=>r.ok?r.json():null).then(j=>save(j&&j.stargazers_count)).catch(()=>{}))})</script>"""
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
    # ?ref=xxx 只用于统计来源（服务器已记录）：从地址栏去掉，免得访客转发时把来源带过去
    out.append("<script>if(/[?&]ref=/.test(location.search)){const u=new URL(location.href);u.searchParams.delete('ref');"
               "history.replaceState(null,'',u.pathname+u.search+u.hash)}</script>")
    if cfg.get("repo_url"):
        out += [f"<style>{STAR_CSS}</style>",
                STAR_JS.replace("__REPO_PATH__", e(cfg["repo_url"].rstrip("/").split("github.com/")[-1]))]
    return "\n".join(out)


# 作者徽章（详情页"作者徽章"按钮复制的 Markdown 引用它）：shields 风格，20px 高
BADGE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="162" height="20" role="img" aria-label="Featured on RoboFig">
<title>Featured on RoboFig</title>
<defs><linearGradient id="g" x1="0" x2="1"><stop offset="0" stop-color="#e5383b"/><stop offset=".17" stop-color="#f3722c"/><stop offset=".33" stop-color="#d9a400"/><stop offset=".5" stop-color="#2a9d55"/><stop offset=".67" stop-color="#1f7ae0"/><stop offset=".83" stop-color="#6a4cdf"/><stop offset="1" stop-color="#c2378f"/></linearGradient>
<linearGradient id="s" x2="0" y2="1"><stop offset="0" stop-color="#bbb" stop-opacity=".1"/><stop offset="1" stop-opacity=".1"/></linearGradient>
<clipPath id="r"><rect width="162" height="20" rx="3"/></clipPath></defs>
<g clip-path="url(#r)"><rect width="162" height="20" fill="url(#g)"/><rect width="98" height="20" fill="#000" fill-opacity=".28"/><rect width="162" height="20" fill="url(#s)"/></g>
<g transform="translate(5 3)"><path d="M1.6 13.6h7.6l-1.1-2.1H2.7z" fill="#fff"/>
<g fill="none" stroke="#fff" stroke-linecap="round" stroke-linejoin="round">
<path d="M5.4 11.2V8.6L8 3.4l3.9 2.1" stroke-width="2"/>
<path d="M11.9 5.5v1.6M10.5 7.4h2.8M10.7 7.4v2.1M13.1 7.4v2.1" stroke-width="1.3"/></g>
<circle cx="5.4" cy="8.6" r="1.6" fill="#fff"/><circle cx="8" cy="3.4" r="1.6" fill="#fff"/></g>
<g fill="#fff" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" font-size="11" text-rendering="geometricPrecision">
<text x="22" y="15" fill="#010101" fill-opacity=".3" textLength="70">Featured on</text><text x="22" y="14" textLength="70">Featured on</text>
<text x="104" y="15" fill="#010101" fill-opacity=".35" textLength="50" font-weight="bold">RoboFig</text><text x="104" y="14" textLength="50" font-weight="bold">RoboFig</text></g></svg>
"""

def _fill(tmpl: Path, cfg: dict, extra: dict) -> str:
    e = html.escape
    name, repo = e(cfg.get("name") or "RoboFig"), e(cfg.get("repo_url") or "")
    star = (f'<a class="star" href="{repo}" target="_blank" rel="noopener" title="Star on GitHub">{GH_ICON}'
            f'<span>Star</span><b hidden></b></a>') if repo else ""
    out = tmpl.read_text()
    for k, v in {**extra,
                 "__REPO_LINK__": star,
                 "__LOGO__": LOGO_SVG,
                 "__REPO_NAV__": star,
                 "__HEAD__": _head(cfg),
                 "__NAME__": name}.items():
        out = out.replace(k, v)
    return out


def _about_parts(rows: list[dict], cfg: dict) -> dict:
    e = html.escape
    repo, mail = e(cfg.get("repo_url") or ""), e(cfg.get("contact") or "")
    # 收录范围：按会议系列合并成一段（年份写成区间）
    groups = {}
    for r in rows:
        v = r["venue"].replace("SIGGRAPH Asia", "SIGGRAPH")
        g = groups.setdefault(v, [0, set()])
        g[0] += 1
        g[1].add(int(r["year"]))
    yrs = lambda ys: f"{min(ys)}–{max(ys)}" if len(ys) > 1 else f"{min(ys)}"  # noqa: E731
    robo = [v for v in ("CoRL", "RSS") if v in groups]
    gfx = [v for v in ("SIGGRAPH",) if v in groups]
    top = [v for v in ("Top-cited",) if v in groups]
    ml = sorted(v for v in groups if v not in robo + gfx + top)
    n_ml = sum(groups[v][0] for v in ml)
    ml_years = set().union(*(groups[v][1] for v in ml)) if ml else set()
    zh_parts = [f"{v} {yrs(groups[v][1])}（{groups[v][0]} 张）" for v in robo]
    zh_parts += [f"SIGGRAPH / SIGGRAPH Asia {yrs(groups['SIGGRAPH'][1])}（{groups['SIGGRAPH'][0]} 张）"] if gfx else []
    zh_parts += [f"{'、'.join(ml)} {yrs(ml_years)} 中的机器人与具身智能论文（{n_ml} 张）"] if ml else []
    zh_parts += [f"{yrs(groups['Top-cited'][1])} 年被引最多的机器人论文（{groups['Top-cited'][0]} 张）"] if top else []
    en_parts = [f"{v} {yrs(groups[v][1])} ({groups[v][0]})" for v in robo]
    en_parts += [f"SIGGRAPH / SIGGRAPH Asia {yrs(groups['SIGGRAPH'][1])} ({groups['SIGGRAPH'][0]})"] if gfx else []
    en_parts += [f"robotics & embodied-AI papers from {', '.join(ml)} {yrs(ml_years)} ({n_ml})"] if ml else []
    en_parts += [f"the most-cited robotics papers of {yrs(groups['Top-cited'][1])} ({groups['Top-cited'][0]})"] if top else []
    stats_zh = f"<p>目前共收录 <b>{len(rows)}</b> 张主图：{'，'.join(zh_parts)}。持续扩充中。</p>"
    stats_en = f"<p><b>{len(rows)}</b> teaser figures so far: {'; '.join(en_parts)}. More are being added.</p>"
    issue = f'<a href="{repo}/issues" target="_blank" rel="noopener">GitHub Issues</a>' if repo else ""
    email = f'<a href="mailto:{mail}">{mail}</a>' if mail else ""
    zh = "通过" + "或".join(x for x in (f"在 {issue} 提交" if issue else "", f"发邮件至 {email}" if email else "") if x) \
        if (issue or email) else "联系站点维护者"
    en = " or ".join(x for x in (f"open an issue on {issue}" if issue else "", f"email {email}" if email else "") if x) \
        if (issue or email) else "contact the site maintainer"
    star = (f'<a class="star" href="{repo}" target="_blank" rel="noopener">{GH_ICON}<span>Star on GitHub</span><b hidden></b></a>')
    oss_zh = (f'<div class="oss"><p>⭐ <b>代码全部开源</b>（抽图、打标签、建站）。觉得有用的话，欢迎去 GitHub 点个 Star，'
              f'这是对我们最大的支持；也欢迎提 Issue 推荐论文。</p>{star}</div>') if repo else ""
    oss_en = (f'<div class="oss"><p>⭐ <b>Fully open source</b> (figure extraction, tagging, website). If you find it useful, '
              f'please star it on GitHub — it helps a lot. Issues suggesting papers are welcome.</p>{star}</div>') if repo else ""
    return {"__STATS_ZH__": stats_zh, "__STATS_EN__": stats_en,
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
    summ = {(x["key"], x["pid"]): x for x in read_jsonl(META / "summaries.jsonl")}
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
        sm = summ.get((r["key"], r["pid"]))  # 三句话读懂：问题 / 方法 / 结果
        if sm:
            row["tldr"] = [sm["problem"], sm["idea"], sm["result"]]
            row["tldr_zh"] = [sm["problem_zh"], sm["idea_zh"], sm["result_zh"]]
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


def _fonts(pages: dict[str, str]) -> dict[str, str]:
    """把字体拷到 site/fonts/，地址加上内容哈希（换了字表浏览器不会用旧缓存）。
    每周精选的期标题是生成的，可能有中文标题子集里没有的字：能补就重新取子集，补不了就提示（那几个字会用系统宋体显示）。"""
    out = SITE / "fonts"
    out.mkdir(parents=True, exist_ok=True)
    for f in FONTS.iterdir():
        if f.name != CJK_HEAD and (f.suffix == ".woff2" or f.name.startswith("OFL-")):
            shutil.copyfile(f, out / f.name)
    have = set((FONTS / (CJK_HEAD[:-6] + ".txt")).read_text(encoding="utf-8"))
    heads = "".join(m for s in pages.values() for m in re.findall(r"<h[1-3][^>]*>(.*?)</h[1-3]>", s, re.S))
    missing = set(_CJK.findall(heads)) - have
    cjk = (FONTS / CJK_HEAD).read_bytes()
    if missing:
        try:
            import io
            from fontTools import subset
            from fontTools.ttLib import TTFont
            font = TTFont(CJK_SRC)
            opt = subset.Options()
            opt.flavor, opt.name_IDs, opt.layout_features = "woff2", ["*"], ["kern", "locl", "ccmp"]
            sub = subset.Subsetter(opt)
            sub.populate(text="".join(sorted(have | missing)))
            sub.subset(font)
            buf = io.BytesIO()
            font.save(buf)
            cjk = buf.getvalue()
        except Exception as e:  # noqa: BLE001  没有完整字体或 fonttools：照旧发布，只缺几个字的衬线
            print(f"[gallery] serif CJK subset lacks {''.join(sorted(missing))} ({type(e).__name__}: {e})")
    (out / CJK_HEAD).write_bytes(cjk)
    ver = {f.name: hashlib.sha1(f.read_bytes()).hexdigest()[:8] for f in out.glob("*.woff2")}
    return {k: re.sub(r'(fonts/([a-z0-9-]+\.woff2))(?=[)"\'])', lambda m: f"{m[1]}?v={ver.get(m[2], '0')}", s) for k, s in pages.items()}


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
    from .similar import run as similar_run
    sim_url = similar_run(rows) or ""
    data = json.dumps(lean, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    labels = json.dumps(LABELS, ensure_ascii=False)
    if OG_SRC.exists():
        shutil.copyfile(OG_SRC, SITE / "og.jpg")
    (SITE / "badge.svg").write_text(BADGE_SVG)
    issues_html, latest = _picks_parts(rows)
    pages = _fonts({
        "index.html": _fill(TEMPLATES / "gallery.html", cfg, {"__DATA__": data, "__LABELS__": labels, "__DETAILS__": det_url, "__SIMILAR__": sim_url,
                                                            "__PICKS_LATEST__": _picks_latest()}),
        "about.html": _fill(TEMPLATES / "about.html", cfg, _about_parts(rows, cfg)),
        "picks.html": _fill(TEMPLATES / "picks.html", cfg, {"__ISSUES__": issues_html, "__LATEST__": latest}),
    })
    for name, text in pages.items():
        (SITE / name).write_text(text)
    print(f"[gallery] {len(rows)} figures ({sum(1 for x in rows if x.get('figure_role'))} tagged) "
          f"-> {SITE / 'index.html'}, about.html")
