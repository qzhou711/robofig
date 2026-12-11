"""命令行入口：python -m robofig <step> [--keys corl2025 rss2025] [--limit N]

步骤：collect -> download -> extract -> thumbs -> gallery，或 all 依次执行；qa 生成质检缩略图；
topics 用文字判断研究主题；tag 用本地视觉模型看图打标签（需先启动模型服务）。
picks propose|publish 每周精选（见 robofig/picks.py）；translate 把描述 / 设计要点翻成中文（--out 指定标签文件）。
export 导出公开元数据数据集（不含图片）-> data/export/。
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
    ap.add_argument("step", choices=["collect", "download", "extract", "thumbs", "gallery", "qa", "tag", "topics", "translate", "rerole", "score", "cites", "export", "summary", "all"])
    ap.add_argument("--keys", nargs="*", help="只处理这些会议（config/venues.yaml 的 key）")
    ap.add_argument("--limit", type=int, help="每个会议只处理前 N 篇（调试用）")
    ap.add_argument("--force", action="store_true", help="extract 时忽略缓存重新抽取")
    ap.add_argument("--model", default="", help="tag：记录用的模型名（服务需先启动，见 scripts/）")
    ap.add_argument("--url", default="", help="tag：模型服务地址（默认自动：3090 隧道优先，其次本机）")
    ap.add_argument("--sample", type=int, default=0, help="score：随机抽这么多张试打")
    ap.add_argument("--dry", default="", help="rerole：只把新判断写到这个文件，不改标签文件")
    ap.add_argument("--out", default="", help="tag：结果写到哪个文件（默认 data/meta/tags.jsonl；对比模型时另写一个）")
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
        from pathlib import Path
        from .common import llm_base
        url = a.url or llm_base()
        if not url:
            raise SystemExit("[tag] 没有可用的模型服务（3090 隧道和本机 8080 都不在）")
        kw = {"out": Path(a.out)} if a.out else {}
        tag.run(a.keys, a.limit, url=url, model=a.model, **kw)
    if a.step == "translate":
        from pathlib import Path
        from . import translate
        translate.run(Path(a.out) if a.out else translate.META / "tags.jsonl", a.limit, a.url or None)
    if a.step == "summary":
        from . import summary
        summary.run(a.limit, a.url or None, redo_flagged=bool(__import__('os').environ.get('REDO_FLAGGED')))
    if a.step == "rerole":
        from pathlib import Path
        from .common import META, llm_base
        url = a.url or llm_base(gpu_only=True)
        if not url:
            raise SystemExit("[rerole] 3090 模型服务不在线")
        dry = Path(a.dry) if a.dry else None
        tag.rerole(Path(a.out) if a.out else META / "tags.jsonl", url, a.limit, dry)
    if a.step == "score":
        from . import score
        from .common import llm_base
        url = a.url or llm_base(gpu_only=True)
        if not url:
            raise SystemExit("[score] 3090 模型服务不在线")
        score.run(url, a.limit, a.sample or None)
    if a.step == "export":
        from . import export
        return export.run()
    if a.step == "cites":
        from . import cites
        cites.run()
    if a.step == "topics":
        topics.run(a.keys)


if __name__ == "__main__":
    main()
