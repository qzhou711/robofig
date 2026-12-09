"""命令行入口：python -m robofig <step> [--keys corl2025 rss2025] [--limit N]

步骤：collect -> download -> extract -> thumbs -> gallery，或 all 依次执行；qa 生成质检缩略图；
topics 用文字判断研究主题；tag 用本地视觉模型看图打标签（需先启动模型服务）。
picks propose|publish 每周精选（见 robofig/picks.py）。
"""
from __future__ import annotations

import argparse
import sys

from . import collect, download, extract, gallery, qa, tag, thumbs, topics


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "picks":  # 每周精选有自己的参数
        from . import picks
        return picks.run(sys.argv[2:])
    ap = argparse.ArgumentParser(prog="robofig")
    ap.add_argument("step", choices=["collect", "download", "extract", "thumbs", "gallery", "qa", "tag", "topics", "all"])
    ap.add_argument("--keys", nargs="*", help="只处理这些会议（config/venues.yaml 的 key）")
    ap.add_argument("--limit", type=int, help="每个会议只处理前 N 篇（调试用）")
    ap.add_argument("--force", action="store_true", help="extract 时忽略缓存重新抽取")
    ap.add_argument("--model", default="", help="tag：记录用的模型名（服务需先启动，见 scripts/）")
    a = ap.parse_args()

    if a.step in ("collect", "all"):
        collect.run(a.keys)
    if a.step in ("download", "all"):
        download.run(a.keys, a.limit)
    if a.step in ("extract", "all"):
        extract.run(a.keys, a.limit, a.force)
    if a.step in ("thumbs", "all"):
        thumbs.run(a.keys, a.force)
    if a.step in ("gallery", "all"):
        gallery.run()
    if a.step == "qa":
        qa.run(a.keys)
    if a.step == "tag":
        tag.run(a.keys, a.limit, model=a.model)
    if a.step == "topics":
        topics.run(a.keys)


if __name__ == "__main__":
    main()
