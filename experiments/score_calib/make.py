"""打分校准：从已打分的图里挑 30 对，模型两两比较（换位两次），生成 /admin/compare 页给人选；
人选完后用 eval 子命令算一致率。

  python experiments/score_calib/make.py build      # 挑对 + 模型比较 + 生成页面
  python experiments/score_calib/make.py eval "calib 1:A 2:B 3:= ..."
"""
import html
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from robofig import score  # noqa: E402
from robofig.common import FIGURES_INDEX, META, read_jsonl  # noqa: E402

PAIRS = META / "calib_pairs.json"
URL = "http://127.0.0.1:18080"


def build() -> None:
    figs = {(f["key"], f["pid"]): f for f in read_jsonl(FIGURES_INDEX)}
    sc = [s for s in read_jsonl(score.SCORES) if s.get("score_version") == score.SCORE_VERSION]
    rnd = random.Random(5)
    rnd.shuffle(sc)
    buckets = {"big": [], "mid": [], "small": []}  # 两张总分差距：大 ≥25 / 中 10–25 / 小 <10，各 10 对
    used = set()
    for i, a in enumerate(sc):
        for b in sc[i + 1:]:
            if {a["pid"], b["pid"]} & used:
                continue
            g = abs(a["total"] - b["total"])
            k = "big" if g >= 25 else "mid" if g >= 10 else "small"
            if len(buckets[k]) < 10:
                buckets[k].append((a, b))
                used |= {a["pid"], b["pid"]}
                break
    pairs = [p for k in ("big", "mid", "small") for p in buckets[k]]
    rnd.shuffle(pairs)
    out = []
    for n, (a, b) in enumerate(pairs, 1):
        fa, fb = figs[(a["key"], a["pid"])], figs[(b["key"], b["pid"])]
        if rnd.random() < 0.5:  # 页面上左右随机，避免高分总在一边
            a, b, fa, fb = b, a, fb, fa
        r = score.pair(fa, fb, URL)
        print(n, a["total"], b["total"], r["winner"], flush=True)
        out.append({"n": n, "a": [a["key"], a["pid"]], "b": [b["key"], b["pid"]],
                    "rubric": [a["total"], b["total"]], "model": r})
    PAIRS.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    page(out, figs)


def page(out: list, figs: dict) -> None:
    def img(k):
        f = figs[tuple(k)]
        return (f'<a href="/data/{f["image"]}" target=_blank><img src="/data/thumbs/{k[0]}/{k[1]}_720.webp" loading=lazy></a>'
                f'<div class=t>{html.escape(f["title"])} · {html.escape(f["venue"])} {f["year"]}</div>')
    cards = []
    for p in out:
        n = p["n"]
        opts = "".join(f'<label><input type=radio name="c{n}" value="{v}" onchange=upd()> {t}</label> '
                       for v, t in [("A", "左边更好"), ("=", "差不多"), ("B", "右边更好")])
        cards.append(f'<section><div class=g>第 {n} 对</div><div class=pair><div>{img(p["a"])}</div><div>{img(p["b"])}</div></div>'
                     f'<div class=opts>{opts}</div></section>')
    html_page = f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>打分校准</title><style>body{{font:15px/1.55 system-ui,sans-serif;max-width:1200px;margin:0 auto;padding:16px;color:#222}}
section{{border:1px solid #ddd;border-radius:10px;padding:12px 14px;margin:18px 0}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}
@media(max-width:760px){{.pair{{grid-template-columns:1fr}}}}img{{max-width:100%;display:block;border-radius:6px;border:1px solid #eee}}
.t{{color:#666;font-size:13px;margin-top:4px}}.g{{color:#777;font-size:13px;margin-bottom:6px}}.opts{{margin-top:10px;font-size:16px}}.opts label{{margin-right:18px}}
#out{{position:sticky;bottom:0;background:#fff;border-top:1px solid #ddd;padding:10px 0;font-family:monospace;word-break:break-all}}</style>
<h1>打分校准：哪张第一张图设计得更好？</h1>
<p>共 30 对。只看<b>设计</b>，不看研究本身。主要看：5 秒内能否看懂论文做了什么、会不会让你想读、视觉焦点是否清楚、制作是否讲究、缩小后是否看得清。
拿不准就选"差不多"。点图可看原图。模型的判断没有放在页面上，免得影响你。</p>
{''.join(cards)}<div id=out>（选完后这里出现汇总，复制发给我）</div>
<script>function upd(){{const v=[...document.querySelectorAll('input:checked')].map(x=>x.name.slice(1)+':'+x.value);
document.getElementById('out').textContent='calib '+v.join(' ')+'  ('+v.length+'/30)'}}</script>"""
    (META / "compare.html").write_text(html_page)


def evaluate(s: str) -> None:
    out = {p["n"]: p for p in json.loads(PAIRS.read_text())}
    human = {int(n): v for n, v in re.findall(r"(\d+):([AB=])", s)}
    agree = {"rubric": [0, 0], "pair": [0, 0]}
    for n, h in human.items():
        if h == "=":
            continue
        p = out[n]
        ra, rb = p["rubric"]
        if ra != rb:
            agree["rubric"][1] += 1
            agree["rubric"][0] += (ra > rb) == (h == "A")
        w = p["model"]["winner"]
        if w != "tie":
            agree["pair"][1] += 1
            agree["pair"][0] += (w == "a") == (h == "A")
        print(n, h, f"rubric {ra}-{rb}", "pair", w)
    for k, (a, t) in agree.items():
        print(f"{k}: {a}/{t} = {a / max(t, 1):.0%}")


if __name__ == "__main__":
    build() if sys.argv[1] == "build" else evaluate(sys.argv[2])
