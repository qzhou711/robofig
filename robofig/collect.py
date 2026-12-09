"""第 1 步：抓会议论文列表 -> data/meta/papers/<key>.jsonl

每行：{key, pid, venue, year, title, authors, pdf_url, page_url}
"""
from __future__ import annotations

import ast
import json
import re
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from . import arxiv
from .common import HTTP_HEADERS, META, llm_base, load_venues, papers_path, read_jsonl, write_jsonl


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


# ---- 大型 ML / CV 会议：从 Hugging Face 上公开整理的论文数据集取列表（ai-conferences/<会议年份>）----
# 带标题、作者、摘要和 arXiv 编号；不用访问 OpenReview（匿名访问会弹出反爬验证）。CVF 会议用官方 PDF，其余用 arXiv。
HF_CACHE = META / "hf"
ROBOT_KW = re.compile(r"\b(robot\w*|manipulat\w*|grasp\w*|embodied|humanoid|locomotion|dexterous|vision-language-action|"
                      r"VLA|teleoperat\w*|legged|quadruped|sim-to-real|sim2real|bimanual|end-effector)\b", re.I)


def parse_hf(url: str) -> list[dict]:
    """url 形如 hf:ai-conferences/ICLR2026。先用关键词粗筛出机器人相关论文（之后再由模型复核，见 screen）。"""
    import pyarrow.parquet as pq
    repo = url.removeprefix("hf:")
    f = HF_CACHE / (repo.replace("/", "__") + ".parquet")
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(f"https://huggingface.co/datasets/{repo}/resolve/main/data/train-00000-of-00001.parquet",
                         headers=HTTP_HEADERS, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    out = []
    for p in pq.read_table(f).to_pylist():
        title, abstract = p.get("title") or "", p.get("abstract") or ""
        area = str(p.get("primary_area") or "")
        if not (ROBOT_KW.search(title) or len(ROBOT_KW.findall(abstract)) >= 2 or "robot" in area.lower()):
            continue
        aid = p.get("arxiv_id") or ""
        cvf_pdf = p.get("pdf_url") if str(p.get("pdf_url") or "").startswith("https://openaccess.thecvf.com") else ""
        pdf = cvf_pdf or (f"https://arxiv.org/pdf/{aid}" if aid else "")
        if not pdf:
            continue
        try:
            authors = ast.literal_eval(p.get("authors") or "[]")
        except (ValueError, SyntaxError):
            authors = []
        pid = re.sub(r"[^A-Za-z0-9_-]", "", str(p["paper_id"]))[:80]
        out.append(dict(pid=pid, title=title, authors=list(authors), pdf_url=pdf, arxiv_id=aid, abstract=abstract,
                        page_url=p.get("cvf_url") or p.get("paper_url") or (f"https://arxiv.org/abs/{aid}" if aid else "")))
    return out


SCREEN = META / "screen.jsonl"
SCREEN_PROMPT = """Is this paper a ROBOTICS paper, i.e. its main subject is robots or embodied agents acting in the physical world
(manipulation, grasping, locomotion, humanoids, robot navigation, robot learning, vision-language-action models, sim-to-real,
teleoperation, robot hardware/control)? Answer false for papers that only mention robots as a possible application, and for
pure computer vision, autonomous-driving perception, video generation, games or generic RL benchmarks without a robot.
Return JSON {{"robotics": true/false}}.

Title: {title}
Abstract: {abstract}"""


def screen(key: str, rows: list[dict]) -> list[dict]:
    """用模型读标题 + 摘要复核是否是机器人论文；结果缓存在 data/meta/screen.jsonl，重跑不重复问。"""
    cache = {(r["key"], r["pid"]): r["robotics"] for r in read_jsonl(SCREEN)}
    url = llm_base()
    keep = []
    for r in rows:
        k = (key, r["pid"])
        if k not in cache:
            if not url:
                raise SystemExit("[collect] screen 需要模型服务（3090 隧道或本机 8080）")
            body = {"messages": [{"role": "user", "content": SCREEN_PROMPT.format(title=r["title"], abstract=r["abstract"][:2500])}],
                    "temperature": 0, "max_tokens": 20, "response_format": {"type": "json_object", "schema": {
                        "type": "object", "properties": {"robotics": {"type": "boolean"}}, "required": ["robotics"]}}}
            resp = requests.post(f"{url}/v1/chat/completions", json=body, timeout=300)
            resp.raise_for_status()
            cache[k] = bool(json.loads(resp.json()["choices"][0]["message"]["content"])["robotics"])
            with open(SCREEN, "a") as fh:
                fh.write(json.dumps({"key": key, "pid": r["pid"], "robotics": cache[k]}) + "\n")
        if cache[k]:
            keep.append(r)
    print(f"[collect] {key}: model screen kept {len(keep)}/{len(rows)}")
    return keep


PARSERS = {"pmlr": parse_pmlr, "rss": parse_rss, "crossref": parse_crossref, "hf": parse_hf}


def run(keys: list[str] | None = None) -> None:
    venues = load_venues()
    for key, cfg in venues.items():
        if keys and key not in keys:
            continue
        rows = PARSERS[cfg["type"]](cfg["url"])
        if cfg.get("screen"):
            rows = screen(key, rows)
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
