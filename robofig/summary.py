"""三句话读懂论文：从 PDF 前两页（摘要 + 引言）生成"问题 / 方法 / 结果"三句，中英各一份 -> data/meta/summaries.jsonl

用法：python -m robofig summary [--limit N] [--url URL]
需要模型服务（3090 隧道优先）。只处理图库里有主图的论文；已生成的（同一 PROMPT_VERSION）跳过，可中断续跑。
"""
from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from .common import DATA, FIGURES_INDEX, META, llm_base, read_jsonl

OUT = META / "summaries.jsonl"
PROMPT_VERSION = "s1"
MAX_CHARS = 7000  # 约两页：摘要 + 引言（引言末尾通常是贡献列表）

PROMPT = """Below is the beginning (abstract and introduction) of a research paper, plus the caption of its first figure.
Write exactly three sentences that let a busy researcher grasp the paper in 15 seconds:

1. problem — the concrete problem or gap it tackles and why it matters (no generic "X is important" openers).
2. idea — the key idea or method that sets it apart; name the method if it has a name.
3. result — the strongest concrete evidence it gives (tasks, real robot vs. simulation, numbers such as success rate or speed-up). Use only facts stated in the text; never invent numbers.

Rules: each sentence at most 35 words, plain language, no hype words (novel, groundbreaking, state-of-the-art unless quantified), do not start with "This paper" or "The authors".
Then give the same three sentences in natural Simplified Chinese (each at most 60 characters; keep method names and acronyms in English).
Return JSON {{"problem": "...", "idea": "...", "result": "...", "problem_zh": "...", "idea_zh": "...", "result_zh": "..."}}.

Title: {title}
Figure 1 caption: {caption}

Paper text:
{text}"""

FIELDS = ["problem", "idea", "result", "problem_zh", "idea_zh", "result_zh"]


def paper_text(key: str, pid: str) -> str:
    import pymupdf
    p = DATA / "pdfs" / key / f"{pid}.pdf"
    with pymupdf.open(p) as d:
        t = "".join(d[i].get_text() for i in range(min(3, len(d))))
    t = re.sub(r"-\n(?=[a-z])", "", t)          # 断词连字符
    t = re.sub(r"[ \t]*\n[ \t]*", " ", t)
    t = re.sub(r"\s{2,}", " ", t)
    m = re.search(r"\b(Abstract|ABSTRACT)\b", t)  # 跳过作者与单位
    if m and m.start() < 3000:
        t = t[m.start():]
    return t[:MAX_CHARS]


def _nums(s: str) -> set[str]:
    s = re.sub(r"(?<=\d)[,\s\u2009\u202f]+(?=\d{3}\b)", "", s)  # 580, 000 / 54 000 -> 580000
    return set(re.findall(r"\d+(?:\.\d+)?", s.replace(",", "")))


def summarize(f: dict, url: str) -> dict:
    """生成一次；英文里出现原文没有的数字（模型凭记忆补的）就重写一次，仍有则保留并标记 unchecked_numbers。"""
    text = paper_text(f["key"], f["pid"])
    src = _nums(text + " " + f["title"] + " " + (f.get("caption") or ""))
    out, bad = {}, set()
    for attempt in range(3):
        avoid = f"\n\nThese numbers do NOT appear in the paper text, so do not use them: {', '.join(sorted(bad))}." if bad else ""
        out = _ask(f, text, url, temperature=0.2 if attempt == 0 else 0.0, extra=avoid)
        bad = _nums(" ".join(out[k] for k in ("problem", "idea", "result"))) - src
        if not bad:
            return out
    out["unchecked_numbers"] = sorted(bad)
    return out


def _ask(f: dict, text: str, url: str, temperature: float, extra: str = "") -> dict:
    schema = {"type": "object", "properties": {k: {"type": "string", "maxLength": 300} for k in FIELDS}, "required": FIELDS}
    body = {"messages": [{"role": "user", "content": PROMPT.format(
                title=f["title"], caption=(f.get("caption") or "")[:600], text=text) + extra}],
            "temperature": temperature, "max_tokens": 900, "response_format": {"type": "json_object", "schema": schema}}
    r = requests.post(f"{url}/v1/chat/completions", json=body, timeout=900)
    r.raise_for_status()
    j = json.loads(r.json()["choices"][0]["message"]["content"])
    return {k: " ".join(j[k].split()) for k in FIELDS}


def run(limit: int | None = None, url: str | None = None, workers: int = 2, redo_flagged: bool = False) -> None:
    import fcntl
    lock = open(META / ".summary.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("[summary] another run is in progress, skip", flush=True)
        return
    url = url or llm_base(gpu_only=True)
    if not url:
        raise SystemExit("[summary] 3090 模型服务不在线")
    latest = {(r["key"], r["pid"]): r for r in read_jsonl(OUT) if r.get("v") == PROMPT_VERSION}
    have = {k for k, r in latest.items() if not (redo_flagged and r.get("unchecked_numbers"))}
    seen, todo = set(), []
    for f in read_jsonl(FIGURES_INDEX):
        k = (f["key"], f["pid"])
        if f.get("status") == "ok" and k not in have and k not in seen \
                and (DATA / "pdfs" / f["key"] / f"{f['pid']}.pdf").exists():
            seen.add(k)
            todo.append(f)
    todo = todo[:limit]
    print(f"[summary] {len(todo)} to do ({len(have)} done) via {url}", flush=True)

    def job(f):
        t0 = time.time()
        try:
            return f, summarize(f, url), time.time() - t0, None
        except Exception as e:  # noqa: BLE001
            return f, None, time.time() - t0, e

    fails = 0
    with ThreadPoolExecutor(workers) as ex:
        for i, (f, s, dt, err) in enumerate(ex.map(job, todo), 1):
            if err:
                print(f"  fail {f['key']}/{f['pid']}: {str(err)[:120]}", flush=True)
                fails += 1
                if fails >= 5:
                    raise SystemExit("[summary] 5 consecutive failures, stopping")
                continue
            fails = 0
            with open(OUT, "a") as fh:
                fh.write(json.dumps({"key": f["key"], "pid": f["pid"], "v": PROMPT_VERSION, **s}, ensure_ascii=False) + "\n")
            print(f"  [{i}/{len(todo)}] {f['key']}/{f['pid']} {dt:.1f}s {s['idea_zh'][:40]}", flush=True)
