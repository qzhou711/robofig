"""生成网页用的 WebP 缩略图 -> data/thumbs/<key>/<pid>_<宽>.webp（原图 PNG 不动）

  480 / 720 px：列表卡片（浏览器按屏幕清晰度自动选，见 gallery.py 的 srcset）
  1600 px     ：点开放大
选型依据（60 张实测，SSIM 越接近 1 越像原图）：WebP q80 在 720px 时平均 28KB、SSIM 0.988；
AVIF 更小但带小字的示意图最差 SSIM 明显下降，所以不用。原图比目标宽度小时不放大。
已生成且比原图新的会跳过。
"""
from __future__ import annotations

from PIL import Image

from .common import DATA, FIGURES_INDEX, read_jsonl

SIZES = {480: 80, 720: 80, 1600: 85}  # 宽度 -> WebP 质量
THUMBS = DATA / "thumbs"


def thumb_rel(key: str, pid: str, width: int) -> str:
    """相对 data/ 的路径，供 gallery 引用。"""
    return f"thumbs/{key}/{pid}_{width}.webp"


def run(keys: list[str] | None = None, force: bool = False) -> None:
    figs = [f for f in read_jsonl(FIGURES_INDEX)
            if f.get("status") == "ok" and (not keys or f["key"] in keys)]
    made = 0
    for i, f in enumerate(figs, 1):
        src = DATA / f["image"]
        outs = {w: DATA / thumb_rel(f["key"], f["pid"], w) for w in SIZES}
        if not force and all(o.exists() and o.stat().st_mtime >= src.stat().st_mtime for o in outs.values()):
            continue
        im = Image.open(src).convert("RGB")
        for w, q in SIZES.items():
            t = im.copy()
            t.thumbnail((w, 100_000))  # 只限宽度
            outs[w].parent.mkdir(parents=True, exist_ok=True)
            t.save(outs[w], "WEBP", quality=q, method=4)
        made += 1
        if made % 100 == 0:
            print(f"[thumbs] {i}/{len(figs)}", flush=True)
    print(f"[thumbs] {made} generated, {len(figs) - made} up to date -> {THUMBS}")
