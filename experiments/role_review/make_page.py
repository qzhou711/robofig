"""从 rerole 日志生成 /admin/compare 复核页：teaser 改判 12 张、仍是 teaser 4 张、其他改判 4 张。"""
import html, json, random, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
ZH = {"teaser_concept": "概念 / Teaser", "pipeline_framework": "流程框架", "architecture": "网络结构",
      "results_showcase": "结果展示", "comparison_vs_baseline": "与基线对比", "performance_plot": "性能图表",
      "task_environment_overview": "任务 / 环境总览", "hardware_system": "硬件系统"}
log = Path(sys.argv[1]).read_text()
ch = re.findall(r"\] (\S+)/(\S+) (\w+) -> (\w+)", log)
figs = {(f["key"], f["pid"]): f for f in map(json.loads, open(ROOT / "data/meta/figures.jsonl"))}
random.seed(11)
a = [c for c in ch if c[2] == "teaser_concept" and c[3] != c[2]]
b = [c for c in ch if c[2] == c[3] == "teaser_concept"]
o = [c for c in ch if c[2] != "teaser_concept" and c[3] != c[2]]
n = len(ch)
cnt = lambda i: {r: sum(c[i] == r for c in ch) for r in ZH}
before, after = cnt(2), cnt(3)
pick = [("Teaser → 其他", c) for c in random.sample(a, min(12, len(a)))] + \
       [("仍是 Teaser", c) for c in random.sample(b, min(4, len(b)))] + \
       [("其他改判", c) for c in random.sample(o, min(4, len(o)))]
rows = "".join(f"<tr><td>{ZH[r]}</td><td>{before[r]}</td><td>{after[r]}</td></tr>" for r in ZH)
cards = []
for i, (grp, (k, p, old, new)) in enumerate(pick, 1):
    f = figs[(k, p)]
    opts = "".join(f'<label><input type=radio name="c{i}" value="{v}" onchange=upd()> {t}</label> '
                   for v, t in [("new", "新判断对"), ("old", "旧判断对"), ("both", "都行"), ("neither", "都不对")])
    cards.append(f'<section><div class=g>{i}. {grp} · {k}</div><b>{html.escape(f["title"])}</b>'
                 f'<a href="/data/{f["image"]}" target=_blank><img src="/data/thumbs/{k}/{p}_720.webp" loading=lazy></a>'
                 f'<p>旧：<s>{ZH[old]}</s> → 新：<b>{ZH[new]}</b></p>{opts}</section>')
page = f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>主要作用重判复核</title><style>body{{font:15px/1.55 system-ui,sans-serif;max-width:980px;margin:0 auto;padding:16px;color:#222}}
section{{border:1px solid #ddd;border-radius:10px;padding:12px 14px;margin:18px 0}}img{{max-width:100%;display:block;margin:8px 0;border-radius:6px}}
.g{{color:#777;font-size:13px}}table{{border-collapse:collapse}}td,th{{border:1px solid #ddd;padding:3px 10px;text-align:right}}td:first-child{{text-align:left}}
#out{{position:sticky;bottom:0;background:#fff;border-top:1px solid #ddd;padding:10px 0;font-family:monospace;word-break:break-all}}</style>
<h1>“主要作用”重判复核</h1><p>收紧了 Teaser 的定义：只有以概念示意为主、几乎没有技术细节的图才算；流程 / 大量结果 / 图表 / 硬件 / 任务集为主的图归到对应类别。共重判 {n} 张，其中 {len(a)} 张从 Teaser 改为其他类别，{len(o)} 张在其他类别间改动。</p>
<table><tr><th>类别</th><th>重判前</th><th>重判后</th></tr>{rows}</table>
<p>下面抽 {len(pick)} 张：12 张 Teaser 被改判的、4 张仍是 Teaser 的、4 张其他改动。点图看原图。</p>{''.join(cards)}
<div id=out>（选完后这里出现汇总，复制发给我）</div>
<script>function upd(){{const v=[...document.querySelectorAll('input:checked')].map(x=>x.name.slice(1)+':'+x.value);const c={{}};v.forEach(s=>{{const k=s.split(':')[1];c[k]=(c[k]||0)+1}});
document.getElementById('out').textContent='role-review '+v.join(' ')+' | '+JSON.stringify(c)}}</script>"""
(ROOT / "data/meta/compare.html").write_text(page)
print(n, len(a), len(b), len(o))
