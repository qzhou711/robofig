"""Similar papers for the detail view: every figure's paper is embedded once (title + 3-sentence summary +
caption) with a small local model (BAAI/bge-small-en-v1.5 via fastembed/ONNX, runs on the server CPU),
and the 6 nearest neighbours of each are written to site/similar.json, which the page loads lazily.
Embeddings are cached in data/meta/emb.npz, so a rebuild only embeds new figures.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np

from .common import DATA, ROOT

SITE = ROOT / "site"
EMB = DATA / "meta" / "emb.npz"
MODEL = "BAAI/bge-small-en-v1.5"
K = 6
MIN_SIM = .6


def _text(r: dict) -> str:
    parts = [r.get("title", "")] + list(r.get("tldr") or []) + [r.get("caption") or ""]
    return " ".join(p for p in parts if p)[:2000]


def run(rows: list[dict]) -> str | None:
    """rows = gallery rows (with tldr/caption). Writes site/similar.json and returns its versioned URL."""
    try:
        from fastembed import TextEmbedding
    except ImportError:
        print("[similar] fastembed not installed, skipped", flush=True)
        return None
    ids = [f"{r['key']}/{r['pid']}" for r in rows]
    texts = {i: _text(r) for i, r in zip(ids, rows)}
    h = {i: hashlib.sha1(t.encode()).hexdigest()[:12] for i, t in texts.items()}
    cache = {}
    if EMB.exists():
        z = np.load(EMB)
        cache = {(i, hh): v for i, hh, v in zip(z["ids"].tolist(), z["hash"].tolist(), z["vecs"])}
    todo = [i for i in ids if (i, h[i]) not in cache]
    if todo:
        print(f"[similar] embedding {len(todo)} figures", flush=True)
        model = TextEmbedding(MODEL, cache_dir=str(DATA / "models"))
        for i, v in zip(todo, model.embed([texts[i] for i in todo], batch_size=32)):
            cache[(i, h[i])] = (v / np.linalg.norm(v)).astype(np.float32)
        keep = [(i, h[i]) for i in ids]
        np.savez(EMB, ids=np.array([k[0] for k in keep]), hash=np.array([k[1] for k in keep]),
                 vecs=np.stack([cache[k] for k in keep]))
    M = np.stack([cache[(i, h[i])] for i in ids])
    out = {}
    for s in range(0, len(ids), 512):
        S = M[s:s + 512] @ M.T
        for k, row in enumerate(S):
            row[s + k] = -1
            nn = np.argpartition(-row, K)[:K]
            nn = nn[np.argsort(-row[nn])]
            out[ids[s + k]] = [ids[j] for j in nn if row[j] >= MIN_SIM]
    b = json.dumps(out, separators=(",", ":")).encode()
    (SITE / "similar.json").write_bytes(b)
    print(f"[similar] {len(out)} figures -> site/similar.json", flush=True)
    return "similar.json?v=" + hashlib.sha1(b).hexdigest()[:10]
