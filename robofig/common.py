"""路径、配置和 JSONL 读写等公共工具。"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "venues.yaml"
DATA = ROOT / "data"
META = DATA / "meta"
PAPERS_DIR = META / "papers"          # 每个会议一个 <key>.jsonl
FIGURES_INDEX = META / "figures.jsonl"  # 所有抽图结果
PDFS = DATA / "pdfs"                  # <key>/<pid>.pdf（下载的不可信文件）
FIGURES = DATA / "figures"            # <key>/<pid>.png
SITE = ROOT / "site"

HTTP_HEADERS = {"User-Agent": "robofig-research-crawler/0.1"}

# 视觉模型服务：18080 = 本地 3090 经 SSH 反向隧道转过来（见 scripts/local/），8080 = 本机 CPU 上的 llama-server
GPU_LLM = "http://127.0.0.1:18080"
CPU_LLM = "http://127.0.0.1:8080"


def llm_base(gpu_only: bool = False) -> str | None:
    """返回当前可用的模型服务地址：优先 3090，其次本机；都不在返回 None。"""
    import urllib.request
    for url in ([GPU_LLM] if gpu_only else [GPU_LLM, CPU_LLM]):
        try:
            with urllib.request.urlopen(url + "/health", timeout=3) as r:
                if r.status == 200:
                    return url
        except Exception:  # noqa: BLE001
            pass
    return None


def load_venues() -> dict:
    with open(CONFIG) as f:
        return yaml.safe_load(f)


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    tmp.replace(path)


def papers_path(key: str) -> Path:
    return PAPERS_DIR / f"{key}.jsonl"


def pdf_path(key: str, pid: str) -> Path:
    return PDFS / key / f"{pid}.pdf"


def figure_path(key: str, pid: str) -> Path:
    return FIGURES / key / f"{pid}.png"
