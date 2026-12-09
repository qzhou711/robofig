"""质检：把抽出的图拼成缩略图总览 -> site/qa/<key>_<n>.jpg，并打印失败列表。"""
from __future__ import annotations

from PIL import Image, ImageDraw

from .common import DATA, FIGURES_INDEX, SITE, read_jsonl

CELL, COLS, PER_SHEET = 360, 5, 40


def run(keys: list[str] | None = None) -> None:
    rows = [r for r in read_jsonl(FIGURES_INDEX) if not keys or r["key"] in keys]
    out_dir = SITE / "qa"
    out_dir.mkdir(parents=True, exist_ok=True)
    for r in rows:
        if r["status"] != "ok":
            print(f"  {r['status']:12s} {r['key']}/{r['pid']}  {(r.get('caption') or '')[:60]}")
    for key in sorted({r["key"] for r in rows}):
        ok = [r for r in rows if r["key"] == key and r["status"] == "ok"]
        for s in range(0, len(ok), PER_SHEET):
            chunk = ok[s:s + PER_SHEET]
            nrows = (len(chunk) + COLS - 1) // COLS
            sheet = Image.new("RGB", (COLS * CELL, nrows * (CELL + 18)), (150, 150, 150))
            draw = ImageDraw.Draw(sheet)
            for i, r in enumerate(chunk):
                im = Image.open(DATA / r["image"]).convert("RGB")
                im.thumbnail((CELL - 8, CELL - 8))
                x, y = (i % COLS) * CELL, (i // COLS) * (CELL + 18)
                sheet.paste(im, (x + 4, y + 4))
                draw.text((x + 4, y + CELL), r["pid"], fill=(0, 0, 0))
            path = out_dir / f"{key}_{s // PER_SHEET + 1}.jpg"
            sheet.save(path, quality=80)
            print(f"[qa] {path}")
