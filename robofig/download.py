"""第 2 步：下载 PDF -> data/pdfs/<key>/<pid>.pdf（已存在则跳过，可断点续传）。"""
from __future__ import annotations

import time

import requests
from tqdm import tqdm

from .common import HTTP_HEADERS, load_venues, papers_path, pdf_path, read_jsonl


def run(keys: list[str] | None = None, limit: int | None = None, delay: float = 0.5) -> None:
    session = requests.Session()
    session.headers.update(HTTP_HEADERS)
    for key in load_venues():
        if keys and key not in keys:
            continue
        papers = read_jsonl(papers_path(key))[:limit]
        fails = 0
        for p in tqdm(papers, desc=f"[download] {key}"):
            dst = pdf_path(key, p["pid"])
            if dst.exists() or not p.get("pdf_url"):
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                r = session.get(p["pdf_url"], timeout=120)
                r.raise_for_status()
                if not r.content.startswith(b"%PDF"):
                    raise ValueError("not a PDF")
                tmp = dst.with_suffix(".part")
                tmp.write_bytes(r.content)
                tmp.replace(dst)
            except Exception as e:  # noqa: BLE001 记录后继续
                fails += 1
                tqdm.write(f"  fail {p['pid']}: {e}")
            time.sleep(3 if "arxiv.org" in p["pdf_url"] else delay)  # 对服务器友好，arXiv 要求 ≥3s
        print(f"[download] {key}: done, {fails} failures")
