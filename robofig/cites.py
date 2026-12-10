"""论文引用数（OpenAlex，免费、无需账号）。

1. 每篇论文先找一个 DOI：SIGGRAPH 用 ACM 的 DOI；其余用 arXiv 编号对应的 DOI（10.48550/arxiv.<id>），
   编号来自论文列表、PDF 链接，或按标题查 arXiv（robofig.arxiv，每 3 秒 1 次，有缓存）。
2. 用 OpenAlex 的 DOI 精确过滤一次查 50 篇（每次只占免费额度的 1 个单位，按标题搜索要 10 个），
   OpenAlex 会把 arXiv 版和正式发表版合并，引用数取合并后的。
3. 查不到 DOI 的少数论文，用 OpenAlex 标题搜索补（较贵，每天限量 SEARCH_BUDGET 篇，可分几天补完）。

结果写到 data/meta/cites.json：{"key/pid": {"cites": n, "oa": "W…", "year": y, "t": "2026-12-10"}}。
引用数会变，重跑时超过 REFRESH_DAYS 天的会重新查。
"""
from __future__ import annotations

import glob
import json
import re
import time
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

import requests

from . import arxiv
from .common import FIGURES_INDEX, META, read_jsonl

OUT = META / "cites.json"
MISS = META / "cites_miss.json"  # 标题搜索也没找到的：{"key/pid": "2026-12-10"}，MISS_DAYS 天内不再搜，免得每晚重复花额度
API = "https://api.openalex.org/works"
UA = {"User-Agent": "robofig-research/0.1"}
BATCH = 50
# 免费 API key（每个每天 1 美元额度）：~/.secrets/openalex*.key，不在仓库里；一个用完自动换下一个
API_KEYS = [f.read_text().strip() for f in sorted((Path.home() / ".secrets").glob("openalex*.key"))]
API_KEY = API_KEYS[0] if API_KEYS else ""
SEARCH_BUDGET = 800 * len(API_KEYS) if API_KEYS else 60  # 标题搜索每次 0.001 美元；每个 key 每天约可搜 900 次，留点余量
REFRESH_DAYS = 14
MISS_DAYS = 60


def _papers() -> dict:
    out = {}
    for f in glob.glob(str(META / "papers" / "*.jsonl")):
        k = Path(f).stem
        for p in read_jsonl(Path(f)):
            out[(k, p["pid"])] = p
    return out


def _doi(r: dict, p: dict) -> str | None:
    u = " ".join([r.get("page_url") or "", r.get("pdf_url") or ""])
    m = re.search(r"doi\.org/(10\.\d+/[^\s?#]+)", u)
    if m:
        return m.group(1).lower()
    aid = p.get("arxiv_id")
    if not aid:
        m = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", u)
        aid = m.group(1) if m else None
    return f"10.48550/arxiv.{aid}" if aid else None


def _get(params: dict) -> dict:
    global API_KEY
    for attempt in range(8):
        r = requests.get(API, params={**params, "api_key": API_KEY} if API_KEY else params, headers=UA, timeout=60)
        if r.status_code == 429:
            if "Insufficient budget" in r.text and API_KEY in API_KEYS[:-1]:  # 换下一个 key
                API_KEY = API_KEYS[API_KEYS.index(API_KEY) + 1]
                print("[cites] switch to next OpenAlex key", flush=True)
                continue
            if "Insufficient budget" in r.text or attempt == 7:
                raise SystemExit(f"[cites] OpenAlex 今日免费额度用完：{r.text[:200]}")
            time.sleep(60)  # 短时限速（新 key 每 5 分钟最多花 0.1 美元）：等一分钟再试
            continue
        if r.ok:
            return r.json()
        time.sleep(10 * (attempt + 1))
    raise SystemExit(f"[cites] OpenAlex error {r.status_code}: {r.text[:200]}")  # 不用 raise_for_status：它会把带 key 的 URL 打进日志


def run(lookup_arxiv: bool = True) -> None:
    rows = [r for r in read_jsonl(FIGURES_INDEX) if r.get("status") == "ok" and not r.get("rejected")]
    papers = _papers()
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    today = date.today()
    fresh = lambda fid: fid in old and (today - date.fromisoformat(old[fid]["t"])).days < REFRESH_DAYS  # noqa: E731
    todo = [r for r in rows if not fresh(f"{r['key']}/{r['pid']}")]
    print(f"[cites] {len(todo)} to fetch ({len(rows) - len(todo)} fresh)", flush=True)

    # 1) 没有 DOI / arXiv 编号的，按标题查 arXiv（结果进 arxiv_cache.json）
    need = [r for r in todo if not _doi(r, papers.get((r["key"], r["pid"]), {}))]
    if lookup_arxiv and need:
        print(f"[cites] arXiv title lookup for {need and len(need)} papers (~{len(need) * 3 // 60} min)", flush=True)
        tmp = [{"title": r["title"]} for r in need]
        arxiv.resolve(tmp)
        for r, t in zip(need, tmp):
            if t.get("arxiv_id"):
                papers.setdefault((r["key"], r["pid"]), {})["arxiv_id"] = t["arxiv_id"]

    # 2) DOI 批量查
    by_doi: dict[str, list[str]] = {}
    for r in todo:
        d = _doi(r, papers.get((r["key"], r["pid"]), {}))
        if d:
            by_doi.setdefault(d, []).append(f"{r['key']}/{r['pid']}")
    dois = list(by_doi)
    for i in range(0, len(dois), BATCH):
        chunk = dois[i:i + BATCH]
        j = _get({"filter": "doi:" + "|".join(chunk), "per-page": 200,
                  "select": "id,doi,ids,cited_by_count,publication_year"})
        for w in j.get("results", []):
            cands = {(w.get("doi") or "").lower().removeprefix("https://doi.org/")}
            cands |= {v.lower().removeprefix("https://doi.org/") for k, v in (w.get("ids") or {}).items() if k == "doi"}
            for d in cands & set(chunk):
                for fid in by_doi[d]:
                    old[fid] = {"cites": w["cited_by_count"], "oa": w["id"].rsplit("/", 1)[-1],
                                "year": w.get("publication_year"), "t": today.isoformat()}
        print(f"  doi batch {i // BATCH + 1}/{(len(dois) + BATCH - 1) // BATCH}", flush=True)
        OUT.write_text(json.dumps(old, indent=0))
        time.sleep(1)

    # 3) 剩下的用标题搜索补（限量）
    miss = json.loads(MISS.read_text()) if MISS.exists() else {}
    recent_miss = lambda fid: fid in miss and (today - date.fromisoformat(miss[fid])).days < MISS_DAYS  # noqa: E731
    left = [r for r in todo if not fresh(f"{r['key']}/{r['pid']}") and not recent_miss(f"{r['key']}/{r['pid']}")]
    print(f"[cites] {len(left)} without a DOI match; title search for up to {SEARCH_BUDGET}", flush=True)
    for r in left[:SEARCH_BUDGET]:
        try:
            j = _get({"filter": "title.search:" + re.sub(r"[,|:]", " ", r["title"]), "per-page": 5,
                      "select": "id,display_name,cited_by_count,publication_year"})
        except SystemExit as e:  # 额度用完：保存已查到的，明天继续
            print(e, flush=True)
            break
        key = arxiv._norm(r["title"])
        best = max(j.get("results", []), key=lambda w: SequenceMatcher(None, key, arxiv._norm(w["display_name"] or "")).ratio(),
                   default=None)
        if best and SequenceMatcher(None, key, arxiv._norm(best["display_name"] or "")).ratio() >= arxiv.MIN_SIM:
            old[f"{r['key']}/{r['pid']}"] = {"cites": best["cited_by_count"], "oa": best["id"].rsplit("/", 1)[-1],
                                             "year": best.get("publication_year"), "t": today.isoformat()}
            miss.pop(f"{r['key']}/{r['pid']}", None)
        else:
            miss[f"{r['key']}/{r['pid']}"] = today.isoformat()
        time.sleep(1)
    OUT.write_text(json.dumps(old, indent=0))
    MISS.write_text(json.dumps(miss, indent=0))
    print(f"[cites] done: {sum(f'{r['key']}/{r['pid']}' in old for r in rows)}/{len(rows)} with citation counts", flush=True)
