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
