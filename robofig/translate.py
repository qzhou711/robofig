"""把看图标签里的英文描述和设计要点翻成中文 -> data/meta/tags_zh.jsonl（网页切到中文时显示）。

用法：python -m robofig translate [--tags data/meta/tags.jsonl] [--limit N]
需要模型服务（3090 隧道优先，其次本机）。每条记录带英文原文的哈希：原文变了（例如重新打标签）会自动重翻，
没变的跳过，可以反复执行、中断后续跑。
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import requests

from .common import META, llm_base, read_jsonl

ZH = META / "tags_zh.jsonl"

PROMPT = """Translate the following description and design takeaways of a research paper figure into natural, concise Simplified Chinese.
- Keep method / system names, math symbols and common acronyms as they are (e.g. CASE, Sentinel, πA, VLM, 3D).
- Use standard Chinese robotics / ML terminology; do not add or drop information.
- Return JSON {{"description": "...", "design_takeaways": ["...", ...]}} with exactly {n} takeaways, in the same order.

description: {desc}
design_takeaways:
{tk}"""


def src_hash(desc: str, takeaways: list[str]) -> str:
    return hashlib.sha1(json.dumps([desc or "", takeaways or []], ensure_ascii=False).encode()).hexdigest()[:16]


def load_zh() -> dict[tuple, dict]:
    return {(r["key"], r["pid"]): r for r in read_jsonl(ZH)}


def translate_one(desc: str, tk: list[str], url: str) -> dict:
    n = len(tk)
    schema = {"type": "object", "properties": {
        "description": {"type": "string", "maxLength": 300},
        "design_takeaways": {"type": "array", "items": {"type": "string", "maxLength": 200}, "minItems": n, "maxItems": n}},
        "required": ["description", "design_takeaways"]}
    body = {"messages": [{"role": "user", "content": PROMPT.format(n=n, desc=desc, tk="\n".join(f"- {x}" for x in tk))}],
            "temperature": 0.2, "max_tokens": 700, "response_format": {"type": "json_object", "schema": schema}}
    r = requests.post(f"{url}/v1/chat/completions", json=body, timeout=600)
    r.raise_for_status()
    j = json.loads(r.json()["choices"][0]["message"]["content"])
    return {"description_zh": j["description"].strip(), "design_takeaways_zh": [x.strip() for x in j["design_takeaways"]]}


def run(tags: Path = META / "tags.jsonl", limit: int | None = None, url: str | None = None) -> None:
    url = url or llm_base()
    if not url:
        raise SystemExit("[translate] 没有可用的模型服务")
    latest = {}
    for t in read_jsonl(tags):  # 同一张图多次标注取最后一次，与 gallery 一致
        latest[(t["key"], t["pid"])] = t
    have = load_zh()
    todo = [t for k, t in latest.items() if t.get("description")
            and have.get(k, {}).get("src") != src_hash(t["description"], t.get("design_takeaways") or [])][:limit]
    print(f"[translate] {len(todo)} to translate ({len(latest)} tagged) via {url}", flush=True)
    fails = 0
    for i, t in enumerate(todo, 1):
        t0 = time.time()
        tk = t.get("design_takeaways") or []
        try:
            zh = translate_one(t["description"], tk, url)
            fails = 0
        except Exception as e:  # noqa: BLE001
            print(f"  fail {t['key']}/{t['pid']}: {str(e)[:120]}", flush=True)
            fails += 1
            if fails >= 3:
                raise SystemExit("[translate] 3 consecutive failures, stopping")
            continue
        row = {"key": t["key"], "pid": t["pid"], "src": src_hash(t["description"], tk), **zh}
        with open(ZH, "a") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"  [{i}/{len(todo)}] {t['key']}/{t['pid']} {time.time() - t0:.1f}s {zh['description_zh'][:40]}", flush=True)
