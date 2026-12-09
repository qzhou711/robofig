"""第 1 步：抓会议论文列表 -> data/meta/papers/<key>.jsonl

每行：{key, pid, venue, year, title, authors, pdf_url, page_url}
"""
from __future__ import annotations

import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from . import arxiv
from .common import HTTP_HEADERS, load_venues, papers_path, write_jsonl


def _get(url: str) -> BeautifulSoup:
    r = requests.get(url, headers=HTTP_HEADERS, timeout=60)
    r.raise_for_status()
    return BeautifulSoup(r.text, "html.parser")


def parse_pmlr(url: str) -> list[dict]:
    soup = _get(url)
    out = []
    for div in soup.select("div.paper"):
        title = div.select_one("p.title").get_text(" ", strip=True)
        authors = [a.strip() for a in div.select_one("span.authors").get_text().split(",")]
        links = {a.get_text(strip=True): a["href"] for a in div.select("p.links a")}
        abs_url = links.get("abs", "")
        pid = abs_url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")
        out.append(dict(pid=pid, title=title, authors=authors,
                        pdf_url=links.get("Download PDF", ""), page_url=abs_url,
                        openreview=links.get("OpenReview", "")))
    return out


def parse_rss(url: str) -> list[dict]:
    soup = _get(url)
    out = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        # 论文条目形如 <a href="p001.html">Title</a>，作者在其后的 <i> 里
        if not (href.startswith("p") and href.endswith(".html") and href[1:-5].isdigit()):
            continue
        pid = href[:-5]
        authors_tag = a.find_next("i")
        authors = [x.strip() for x in authors_tag.get_text().split(",")] if authors_tag else []
        out.append(dict(pid=pid, title=a.get_text(" ", strip=True), authors=authors,
                        pdf_url=urljoin(url, f"{pid}.pdf"), page_url=urljoin(url, href)))
    return out


def parse_crossref(url: str) -> list[dict]:
    """url 形如 crossref:0730-0301/44/4 —— 按 ISSN 取某卷某期（如 ACM TOG 的 SIGGRAPH 期）。

    Crossref 是开放元数据 API；只按年份过滤后在本地筛卷期，用游标翻页。
    """
    issn, volume, issue = url.removeprefix("crossref:").split("/")
    year = 2024 + (int(volume) - 43)  # TOG 卷号与年份对应：44 -> 2025
    params = {"filter": f"from-pub-date:{year - 1}-06-01,until-pub-date:{year + 1}-06-30",
              "rows": 1000, "cursor": "*", "select": "DOI,title,volume,issue,author,type"}
    out = []
    while True:
        for _ in range(5):
            r = requests.get(f"https://api.crossref.org/journals/{issn}/works",
                             params=params, headers=HTTP_HEADERS, timeout=120)
            if r.status_code != 429:
                break
            time.sleep(20)
        r.raise_for_status()
        msg = r.json()["message"]
        for x in msg["items"]:
            if x.get("volume") != volume or x.get("issue") != issue or not x.get("title"):
                continue
            title = " ".join(x["title"][0].split())
            authors = [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in x.get("author", [])]
            doi = x["DOI"]
            out.append(dict(pid=doi.rsplit("/", 1)[-1], title=title, authors=authors, doi=doi,
                            pdf_url="", page_url=f"https://doi.org/{doi}"))
        if len(msg["items"]) < params["rows"]:
            break
        params["cursor"] = msg["next-cursor"]
        time.sleep(1)
    return out


PARSERS = {"pmlr": parse_pmlr, "rss": parse_rss, "crossref": parse_crossref}


def run(keys: list[str] | None = None) -> None:
    venues = load_venues()
    for key, cfg in venues.items():
        if keys and key not in keys:
            continue
        rows = PARSERS[cfg["type"]](cfg["url"])
        for r in rows:
            r.update(key=key, venue=cfg["venue"], year=cfg["year"])
        if cfg.get("pdf_source") == "arxiv":
            # 官方 PDF 不可用：改从 arXiv 下载，保留官方链接备查
            arxiv.resolve(rows)
            for r in rows:
                r["proc_pdf_url"] = r["pdf_url"]
                r["pdf_url"] = f"https://arxiv.org/pdf/{r['arxiv_id']}" if r["arxiv_id"] else ""
            found = sum(bool(r["arxiv_id"]) for r in rows)
            print(f"[collect] {key}: arXiv matched {found}/{len(rows)}")
        write_jsonl(papers_path(key), rows)
        print(f"[collect] {key}: {len(rows)} papers -> {papers_path(key)}")
