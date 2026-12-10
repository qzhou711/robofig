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
# 宁滥勿缺：机器人 + 具身智能 + 世界模型 + 自动驾驶 / 无人机等在物理（或仿真）世界中行动的智能体。粗筛后由模型复核（见 screen）
ROBOT_KW = re.compile(
    r"\b(robot\w*|manipulat\w*|grasp\w*|embodied|embodiment|humanoid\w*|locomotion|dexterous|vision-language-action|"
    r"VLA|VLAs|teleoperat\w*|legged|quadruped\w*|sim-to-real|sim2real|real-to-sim|bimanual|end-effector|gripper\w*|"
    r"world models?|world simulat\w*|action-conditioned|interactive (?:video|simulat\w*|environments?)|"
    r"navigation|VLN|visuomotor|imitation learning|behavior cloning|policy learning|motion planning|"
    r"affordance\w*|hand-object|tactile|autonomous driving|self-driving|end-to-end driving|driving scenes?|"
    r"drones?|UAVs?|quadrotor\w*|egocentric|physical (?:world|interaction|reasoning)|household|"
    r"agents? in 3D|3D agents?|habitat|mobile agents?)\b", re.I)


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
        if not (ROBOT_KW.search(title) or ROBOT_KW.search(abstract) or "robot" in area.lower()):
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


def parse_openalex(url: str) -> list[dict]:
    """url 形如 openalex:2026：OpenAlex 里当年发表、标题/摘要含机器人关键词的论文，按被引数从高到低取前 600 篇候选。
    只保留有 arXiv 版本的（PDF 从 arXiv 下载）；之后由模型复核（screen），再按 top 截取。"""
    from .cites import API, API_KEY, UA
    year = url.removeprefix("openalex:")
    kw = ('robot|robots|robotic|robotics|manipulation|humanoid|embodied|locomotion|grasping|"vision-language-action"|'
          '"world model"|"world models"|"autonomous driving"|drone|UAV|navigation|teleoperation|"imitation learning"|"sim-to-real"')
    out, cursor = [], "*"
    for _ in range(3):
        params = {"filter": f"publication_year:{year},title_and_abstract.search:{kw}", "sort": "cited_by_count:desc",
                  "per-page": 200, "cursor": cursor,
                  "select": "id,display_name,cited_by_count,publication_date,authorships,locations,abstract_inverted_index"}
        r = requests.get(API, params={**params, "api_key": API_KEY} if API_KEY else params, headers=UA, timeout=120)
        if not r.ok:
            raise SystemExit(f"[collect] OpenAlex error {r.status_code}: {r.text[:200]}")
        j = r.json()
        for w in j["results"]:
            aid = ""
            for loc in w.get("locations") or []:
                m = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", (loc.get("landing_page_url") or "") + " " + (loc.get("pdf_url") or ""))
                if m:
                    aid = m.group(1)
                    break
            if not aid:
                continue
            inv = w.get("abstract_inverted_index") or {}
            words = sorted((i, t) for t, idx in inv.items() for i in idx)
            out.append(dict(pid=aid.replace(".", "_"), title=w["display_name"] or "", arxiv_id=aid,
                            authors=[a["author"]["display_name"] for a in w.get("authorships") or []][:30],
                            abstract=" ".join(t for _, t in words), pdf_url=f"https://arxiv.org/pdf/{aid}",
                            page_url=f"https://arxiv.org/abs/{aid}", openalex=w["id"].rsplit("/", 1)[-1],
                            cites=w["cited_by_count"], date=w.get("publication_date")))
        cursor = j["meta"].get("next_cursor")
        if not cursor:
            break
    print(f"[collect] OpenAlex {year}: {len(out)} candidates with an arXiv version")
    return out


def _known_papers(skip_key: str) -> tuple[set, set]:
    """其他会议里已收录的论文（arXiv 编号、规范化标题），用来去重。"""
    ids, titles = set(), set()
    for f in (META / "papers").glob("*.jsonl"):
        if f.stem == skip_key:
            continue
        for p in read_jsonl(f):
            if p.get("arxiv_id"):
                ids.add(p["arxiv_id"])
            titles.add(arxiv._norm(p.get("title") or ""))
    return ids, titles


SCREEN = META / "screen.jsonl"
SCREEN_VERSION = "v2"  # v2：放宽到具身智能、世界模型、自动驾驶等，宁滥勿缺
SCREEN_PROMPT = """We collect papers for a gallery of ROBOTICS and EMBODIED AI figures, and we prefer to include too much rather than miss anything.
Answer true if the paper is in ANY way about robots, embodied agents, or the models they use, including:
- robots of any kind: manipulation, grasping, locomotion, humanoids, legged robots, drones / UAVs, mobile robots, hardware, control, tactile sensing;
- robot learning: imitation learning, reinforcement learning for control, vision-language-action (VLA) models, policies, sim-to-real, teleoperation, datasets and benchmarks;
- embodied AI: agents acting in physical or simulated 3D environments, embodied navigation / VLN, household or instruction-following agents, embodied question answering and planning;
- world models: learned simulators, action-conditioned or interactive video / world generation, predictive models of physical dynamics, world models for games or driving that an agent could act in;
- autonomous driving: planning, end-to-end driving, driving world models and simulation, driving perception;
- perception and generation aimed at acting in the world: affordances, hand-object or human-object interaction, egocentric video, 3D scene understanding / reconstruction / spatial reasoning for agents, physical reasoning, human motion that could drive humanoids.
When in doubt, answer true.
Answer false only if the paper clearly has nothing to do with agents acting in the physical or a simulated 3D world,
e.g. pure language models, text or code tasks, image classification, generic image / video generation with no notion of action or physics,
medical imaging, theory, or optimization methods.
Return JSON {{"robotics": true/false}}.

Title: {title}
Abstract: {abstract}"""


def screen(key: str, rows: list[dict]) -> list[dict]:
    """用模型读标题 + 摘要复核是否是机器人论文；结果缓存在 data/meta/screen.jsonl，重跑不重复问。"""
    cache = {}
    for r in read_jsonl(SCREEN):  # v1 判为是的仍算是（v2 更宽）；其余按 v2 重新问
        if r.get("v") == SCREEN_VERSION or r["robotics"]:
            cache[(r["key"], r["pid"])] = r["robotics"]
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
                fh.write(json.dumps({"key": key, "pid": r["pid"], "robotics": cache[k], "v": SCREEN_VERSION}) + "\n")
        if cache[k]:
            keep.append(r)
    print(f"[collect] {key}: model screen kept {len(keep)}/{len(rows)}")
    return keep


PARSERS = {"pmlr": parse_pmlr, "rss": parse_rss, "crossref": parse_crossref, "hf": parse_hf, "openalex": parse_openalex}


def run(keys: list[str] | None = None) -> None:
    venues = load_venues()
    for key, cfg in venues.items():
        if keys and key not in keys:
            continue
        rows = PARSERS[cfg["type"]](cfg["url"])
        if cfg.get("dedup"):  # 跳过其他会议已收录的同一篇论文
            ids, titles = _known_papers(key)
            n0 = len(rows)
            rows = [r for r in rows if r.get("arxiv_id") not in ids and arxiv._norm(r["title"]) not in titles]
            print(f"[collect] {key}: {n0 - len(rows)} already collected under another venue")
        if cfg.get("screen"):
            rows = screen(key, rows)
        if cfg.get("top"):
            rows = rows[:cfg["top"]]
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
