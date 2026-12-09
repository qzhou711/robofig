"""按标题在 arXiv 上找论文，用于官方 PDF 不可用（如 RSS 是扫描版、IEEE 需付费）的会议。

遵守 arXiv API 规范：每 3 秒最多 1 个请求。结果缓存在 data/meta/arxiv_cache.json。
"""
from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher

import requests

from .common import HTTP_HEADERS, META

API = "https://export.arxiv.org/api/query"
CACHE = META / "arxiv_cache.json"
NS = {"a": "http://www.w3.org/2005/Atom"}
MIN_SIM = 0.9


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _search(title: str) -> list[tuple[str, str]]:
    # 逐词 AND 查询会被停用词搞空，改用标题前 7 个词的短语查询
    q = 'ti:"' + " ".join(_norm(title).split()[:7]) + '"'
    r = requests.get(API, params={"search_query": q, "max_results": 5},
                     headers=HTTP_HEADERS, timeout=60)
    r.raise_for_status()
    root = ET.fromstring(r.text)
    out = []
    for e in root.findall("a:entry", NS):
        aid = e.find("a:id", NS).text.rsplit("/abs/", 1)[-1]
        out.append((re.sub(r"v\d+$", "", aid), " ".join(e.find("a:title", NS).text.split())))
    return out


def resolve(papers: list[dict]) -> None:
    """就地给每篇论文加 arxiv_id（找不到则为 None）。"""
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    todo = [p for p in papers if _norm(p["title"]) not in cache]
    for i, p in enumerate(todo):
        key = _norm(p["title"])
        for attempt in range(5):
            try:
                hits = _search(p["title"])
                break
            except Exception as e:  # noqa: BLE001 429 限流时逐步加长等待
                print(f"  arxiv retry {attempt + 1}: {str(e)[:60]}")
                time.sleep(30 * (attempt + 1))
        else:
            continue
        best = max(hits, key=lambda h: SequenceMatcher(None, key, _norm(h[1])).ratio(), default=None)
        sim = SequenceMatcher(None, key, _norm(best[1])).ratio() if best else 0
        cache[key] = best[0] if sim >= MIN_SIM else None
        if (i + 1) % 20 == 0:
            CACHE.write_text(json.dumps(cache, indent=0))
            print(f"  arxiv {i + 1}/{len(todo)}")
        time.sleep(3)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=0))
    for p in papers:
        p["arxiv_id"] = cache.get(_norm(p["title"]))
