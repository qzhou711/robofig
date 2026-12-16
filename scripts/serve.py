"""浏览服务（HTTPS）：浏览页 + 投票 + 访客统计。不暴露 PDF 和代码。

开放内容：
    /site/  /data/figures/  /data/thumbs/   浏览页与图片（--public 时无需密码）
    /api/stars  GET   GitHub Star 数（服务器缓存 5 分钟）
    /api/votes  GET   各图票数 + 当前 IP 投过的图
    /api/vote   POST  {"fig": "<key>/<pid>"}  投票 / 取消（规则见 robofig/sitedb.py）
    /admin/           访客与投票统计（始终需要密码）
数据：data/meta/site.db（见 robofig/sitedb.py）

用法（在项目根目录）：
    setsid -f .venv/bin/python scripts/serve.py --public --domain fig.leanrobo.com >> logs/serve.log 2>&1 < /dev/null
    停止：pkill -f 'scripts/serve[.]py'
首次运行自动生成：
    config/serve_auth.txt   用户名:密码（不进 git）
    config/serve_tls/       自签名证书（不带 --domain 时使用，浏览器会提示"不安全"）
--domain 使用 scripts/cert.sh 申请的 Let's Encrypt 证书。
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hmac
import html
import http.server
import io
import json
import posixpath
import re
import secrets
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from robofig.common import FIGURES_INDEX, read_jsonl  # noqa: E402
from robofig.sitedb import SiteDB, source  # noqa: E402

AUTH_FILE = ROOT / "config" / "serve_auth.txt"
TLS_DIR = ROOT / "config" / "serve_tls"
LE_LIVE = Path.home() / ".local/share/letsencrypt/config/live"  # scripts/cert.sh 的输出位置
ALLOWED = ("/site/", "/data/figures/", "/data/thumbs/")
WEEK_RE = re.compile(r"\d{4}-W\d{2}")
PICKS_LOCK = threading.Lock()
PAGE_PATHS = ("/site/", "/site/index.html", "/site/picks.html", "/site/about.html")  # 记为一次访问的路径
MAX_FAILS = 10  # 同一 IP 10 分钟内密码错误次数上限
MAX_VOTES_PER_MIN = 30  # 同一 IP 每分钟投票 / 取消次数上限
VOTER_COOKIE = "rf_vid"  # 浏览器投票 id（随机，HttpOnly）
VOTER_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
DAILY_CAP = {"orig": 60, "big": 600}  # 每个 IP 每天：原图 PNG / 1600 宽大图的下载上限（防整站批量下载）
DAILY_USE: dict[tuple, int] = defaultdict(int)  # (日期, IP, 类别) -> 次数
IMG_MAX_AGE = 7 * 86400  # 图片浏览器缓存 7 天（文件名不变内容很少变）
GZIP_CACHE: dict[str, tuple[float, bytes]] = {}  # 页面路径 -> (mtime, gzip 后内容)
FAILS: dict[str, list[float]] = defaultdict(list)
VOTE_TIMES: dict[str, list[float]] = defaultdict(list)


def load_auth() -> str:
    if not AUTH_FILE.exists():
        AUTH_FILE.write_text(f"robofig:{secrets.token_urlsafe(15)}\n")
        AUTH_FILE.chmod(0o600)
    return AUTH_FILE.read_text().strip()


def ensure_cert() -> tuple[Path, Path]:
    TLS_DIR.mkdir(parents=True, exist_ok=True)
    crt, key = TLS_DIR / "cert.pem", TLS_DIR / "key.pem"
    if not crt.exists():
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "825",
                        "-subj", "/CN=robofig", "-keyout", str(key), "-out", str(crt)],
                       check=True, capture_output=True)
        key.chmod(0o600)
    return crt, key



# GitHub Star 数：服务器统一去 GitHub 取、缓存 5 分钟，页面只请求本站 /api/stars
# （国内浏览器直连 api.github.com 常失败；未登录 API 每 IP 每小时只有 60 次）
_STARS = {"t": 0.0, "n": None}
_STARS_LOCK = threading.Lock()


def github_stars():
    with _STARS_LOCK:
        if time.time() - _STARS["t"] < 300:
            return _STARS["n"]
        _STARS["t"] = time.time()  # 失败也等 5 分钟再试，避免打爆 GitHub
        try:
            cfg = (ROOT / "config/site.yaml").read_text()
            m = re.search(r'repo_url:\s*"?https://github\.com/([\w.-]+/[\w.-]+?)/?"?\s*$', cfg, re.M)
            req = urllib.request.Request(f"https://api.github.com/repos/{m.group(1)}",
                                         headers={"User-Agent": "robofig-site", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                _STARS["n"] = json.load(r)["stargazers_count"]
        except Exception as ex:
            print(f"[stars] {type(ex).__name__}: {ex}", file=sys.stderr)
        return _STARS["n"]


class Figures:
    """合法的图 id（key/pid）与标题，figures.jsonl 更新后自动重读。"""

    def __init__(self):
        self.mtime = 0.0
        self.info: dict[str, dict] = {}

    def get(self) -> dict[str, dict]:
        m = FIGURES_INDEX.stat().st_mtime
        if m != self.mtime:
            self.info = {f"{f['key']}/{f['pid']}": f for f in read_jsonl(FIGURES_INDEX) if f.get("status") == "ok"}
            self.mtime = m
        return self.info


class Handler(http.server.SimpleHTTPRequestHandler):
    expected = b""
    public = False  # --public：浏览与投票不要密码（/admin/ 始终要）
    db: SiteDB
    figs = Figures()
    timeout = 30  # 慢连接不长期占线程

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    # ---------- 通用 ----------
    proxied = False  # --proxy：在 Nginx 后面，只监听本机，真实 IP 从 X-Real-IP 取

    @property
    def ip(self) -> str:
        peer = self.client_address[0]
        if self.proxied and peer == "127.0.0.1":
            return self.headers.get("X-Real-IP", peer).strip()[:64]
        return peer

    def _over_daily_cap(self, path: str) -> bool:
        """原图 / 大图按 IP 计每日次数，超过上限返回 True（并已发 429）。"""
        kind = "orig" if path.startswith("/data/figures/") else "big" if path.endswith("_1600.webp") else None
        if not kind:
            return False
        day = time.strftime("%Y-%m-%d")
        if DAILY_USE and next(iter(DAILY_USE))[0] != day:  # 跨天：清空昨天的计数
            DAILY_USE.clear()
        key = (day, self.ip, kind)
        if DAILY_USE[key] >= DAILY_CAP[kind]:
            self._send(429, "今天的大图 / 原图查看次数已达上限，明天再来。\nDaily image limit reached.".encode(),
                       "text/plain; charset=utf-8", {"Retry-After": "3600"})
            return True
        DAILY_USE[key] += 1
        return False

    def end_headers(self):  # 网页和图片可被搜索引擎收录；数据、接口、后台不收录；不让别的网站嵌入；图片可缓存
        p = self.path.split("?")[0]
        page = p in ("/", "/site", "/site/") or (p.startswith("/site/") and p.endswith(".html") and not p.startswith("/site/qa/"))
        if page:
            self.send_header("X-Robots-Tag", "max-image-preview:large")
        elif not p.startswith(("/data/thumbs/", "/data/figures/")):  # 图片可以进 Google 图片；数据、接口、后台不收录
            self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("X-Frame-Options", "DENY")
        if self.path.startswith(("/data/figures/", "/data/thumbs/")):
            self.send_header("Cache-Control", f"public, max-age={IMG_MAX_AGE}")
        for c in getattr(self, "_cookies", []):
            self.send_header("Set-Cookie", c)
        self._cookies = []
        super().end_headers()

    def _voter(self) -> str:
        """读取浏览器投票 id，没有就新建并在响应里下发 Cookie。"""
        cookies = dict(kv.strip().split("=", 1) for kv in self.headers.get("Cookie", "").split(";") if "=" in kv)
        vid = cookies.get(VOTER_COOKIE, "")
        if not VOTER_RE.match(vid):
            vid = secrets.token_urlsafe(18)
            self._cookies = [f"{VOTER_COOKIE}={vid}; Max-Age=63072000; Path=/; Secure; HttpOnly; SameSite=Lax"]
        return vid

    def _send_page(self, path: str) -> bool:
        """HTML 页面与 details.json：浏览器支持时 gzip 压缩（约压到 1/4）。返回 False 表示交给静态处理。"""
        f = ROOT / path.lstrip("/")
        if f.is_dir():
            f = f / "index.html"
        if f.suffix not in (".html", ".json") or not f.is_file() or "gzip" not in self.headers.get("Accept-Encoding", ""):
            return False
        m = f.stat().st_mtime
        if GZIP_CACHE.get(path, (0,))[0] != m:
            GZIP_CACHE[path] = (m, gzip.compress(f.read_bytes(), 6))
        ctype = "text/html; charset=utf-8" if f.suffix == ".html" else "application/json"
        self._send(200, GZIP_CACHE[path][1], ctype,
                   {"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
        return True

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _password_ok(self) -> bool:
        now = time.time()
        FAILS[self.ip] = [t for t in FAILS[self.ip] if now - t < 600]
        if len(FAILS[self.ip]) >= MAX_FAILS:
            return False
        got = self.headers.get("Authorization", "").encode()
        if hmac.compare_digest(got, self.expected):
            return True
        if got:
            FAILS[self.ip].append(now)
        return False

    def _ask_password(self) -> None:
        self._send(401, b"", "text/plain", {"WWW-Authenticate": 'Basic realm="RoboFig", charset="UTF-8"'})

    def _paths(self) -> tuple[str, str]:
        raw = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        return raw, posixpath.normpath(raw)

    # ---------- GET ----------
    def _get(self) -> bool:
        """处理特殊路径；返回 True 表示交给静态文件处理。"""
        raw, path = self._paths()
        if raw == "/robots.txt":
            self._send(200, b"User-agent: *\nDisallow: /\n", "text/plain")
            return False
        if raw.startswith("/admin"):
            if not self._password_ok():
                self._ask_password()
            else:
                self._admin_get(raw)
            return False
        if not self.public and not self._password_ok():
            self._ask_password()
            return False
        if raw == "/api/stars":
            self._json(200, {"stars": github_stars()})
            return False
        if raw == "/api/votes":
            self._json(200, {"counts": self.db.counts(), "mine": self.db.mine(self._voter())})
            return False
        if raw in ("/", "/site"):
            qs = urllib.parse.urlsplit(self.path).query  # 保留 ?ref=xxx，统计来源用
            self._send(302, b"", "text/plain", {"Location": "/site/" + ("?" + qs if qs else "")})
            return False
        if not (path + "/").startswith(ALLOWED) or "/." in path:
            self.send_error(404)
            return False
        if self._over_daily_cap(path):
            return False
        if raw in PAGE_PATHS:
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            own = (self.headers.get("Host") or "").split(":")[0].lower()
            src = source(q.get("ref", [""])[0], self.headers.get("Referer", ""), own)
            self.db.visit(self.ip, raw, self.headers.get("User-Agent", ""), src)
            cc = self.db.country_code(self.ip)
            if cc:  # 页面据此选默认语言（中国大陆 / 港澳台中文，其余英文）；用户手动切换后以其选择为准
                self._cookies = getattr(self, "_cookies", []) + [f"rf_cc={cc}; Max-Age=86400; Path=/; Secure; SameSite=Lax"]
        if self._send_page(path + ("/" if raw.endswith("/") else "")):
            return False
        return True

    def list_directory(self, path):  # 不列目录
        self.send_error(404)

    def do_GET(self):
        if self._get():
            super().do_GET()

    def do_HEAD(self):
        if self._get():
            super().do_HEAD()

    # ---------- POST /api/vote ----------
    def do_POST(self):
        raw, _ = self._paths()
        if raw == "/admin/picks/api":
            return self._picks_api()
        if raw == "/admin/compare/submit":  # 对比 / 校准页的选择结果，存到 data/meta/compare_answers.jsonl
            if not self._password_ok():
                return self._ask_password()
            try:
                n = int(self.headers.get("Content-Length", "0"))
                text = self.rfile.read(min(n, 8192)).decode()
            except (ValueError, UnicodeDecodeError):
                return self._json(400, {"error": "bad request"})
            with open(ROOT / "data" / "meta" / "compare_answers.jsonl", "a") as fh:
                fh.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "answer": text}, ensure_ascii=False) + "\n")
            return self._json(200, {"ok": True})
        if raw != "/api/vote":
            return self.send_error(404)
        if not self.public and not self._password_ok():
            return self._ask_password()
        # 只接受本站页面发来的 JSON（别的网站无法替访客投票）
        origin = self.headers.get("Origin")
        if not self.headers.get("Content-Type", "").startswith("application/json") or (
                origin and urllib.parse.urlsplit(origin).netloc != self.headers.get("Host")):
            return self._json(403, {"error": "forbidden"})
        now = time.time()
        VOTE_TIMES[self.ip] = [t for t in VOTE_TIMES[self.ip] if now - t < 60]
        if len(VOTE_TIMES[self.ip]) >= MAX_VOTES_PER_MIN:
            return self._json(429, {"error": "too many votes, slow down"})
        VOTE_TIMES[self.ip].append(now)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            fig = json.loads(self.rfile.read(min(n, 1024)))["fig"]
        except (ValueError, KeyError, TypeError):
            return self._json(400, {"error": "bad request"})
        if fig not in self.figs.get():
            return self._json(404, {"error": "unknown figure"})
        voted, count, err = self.db.toggle(fig, self._voter(), self.ip)
        self._json(200, {"fig": fig, "voted": voted, "count": count, "limited": err})

    # ---------- /admin/picks：每周精选审核 ----------
    def _admin_get(self, raw: str) -> None:
        from robofig import picks
        if raw.rstrip("/") == "/admin/compare":  # 标签对比页（临时生成在 data/meta/compare.html）
            f = ROOT / "data" / "meta" / "compare.html"
            return self._send(200, f.read_bytes(), "text/html; charset=utf-8") if f.exists() else self.send_error(404)
        if raw.rstrip("/") == "/admin/picks":
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            week = q.get("week", [picks.week_id()])[0]
            if not WEEK_RE.fullmatch(week):
                return self.send_error(400)
            state = json.dumps(self._picks_state(week), ensure_ascii=False).replace("</", "<\\/")
            page = (ROOT / "robofig" / "templates" / "admin_picks.html").read_text().replace("__STATE__", state)
            return self._send(200, page.encode(), "text/html; charset=utf-8")
        m = re.fullmatch(r"/admin/picks/xhs/(\d{4}-W\d{2})/(\d\d(?:_cover)?\.jpg)", raw)
        if m:
            f = picks.XHS / m[1] / m[2]
            return self._send(200, f.read_bytes(), "image/jpeg") if f.is_file() else self.send_error(404)
        m = re.fullmatch(r"/admin/picks/xhs/(\d{4}-W\d{2})\.zip", raw)
        if m:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                for f in sorted((picks.XHS / m[1]).glob("*.jpg")):
                    z.write(f, f"robofig_{m[1]}_{f.name}")
            return self._send(200, buf.getvalue(), "application/zip",
                              {"Content-Disposition": f'attachment; filename="robofig_{m[1]}_xhs.zip"'})
        self._send(200, self._admin_page().encode(), "text/html; charset=utf-8")

    def _picks_state(self, week: str) -> dict:
        from robofig import picks
        from robofig.thumbs import thumb_rel
        draft = picks.load_draft(week)
        figs, meta = {}, self.figs.get()
        for c in (draft or {}).get("candidates", []):
            m = meta.get(c["id"], {})
            key, pid = c["id"].split("/", 1)
            figs[c["id"]] = {"title": picks.plain_title(m.get("title", c["id"])),
                             "venue": f"{m.get('venue', '')} {m.get('year', '')}", "thumb": thumb_rel(key, pid, 720)}
        pub = picks.PICKS / f"{week}.json"
        mon, sun = picks.week_range(week)
        return {"week": week, "range": f"{mon:%m.%d} – {sun:%m.%d}", "draft": draft, "figs": figs,
                "published_at": json.loads(pub.read_text()).get("published", "") if pub.exists() else "",
                "xhs": sorted(f.name for f in (picks.XHS / week).glob("*.jpg")) if pub.exists() else []}

    def _picks_api(self) -> None:
        from robofig import picks
        if not self._password_ok():
            return self._ask_password()
        origin = self.headers.get("Origin")
        if not self.headers.get("Content-Type", "").startswith("application/json") or (
                origin and urllib.parse.urlsplit(origin).netloc != self.headers.get("Host")):
            return self._json(403, {"error": "forbidden"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(min(n, 256 * 1024)))
            action, week = req["action"], req["week"]
        except (ValueError, KeyError, TypeError):
            return self._json(400, {"error": "bad request"})
        if action not in ("save", "publish", "propose") or not WEEK_RE.fullmatch(week):
            return self._json(400, {"error": "bad request"})
        with PICKS_LOCK:
            try:
                if action == "propose":
                    picks.propose(week)
                else:
                    old = picks.load_draft(week)
                    if not old:
                        return self._json(400, {"error": "no draft"})
                    new = req.get("draft") or {}
                    for k in ("title_zh", "title_en", "intro_zh", "intro_en"):
                        old[k] = str(new.get(k, old.get(k, "")))[:400]
                    edits = {c.get("id"): c for c in new.get("candidates", []) if isinstance(c, dict)}
                    for c in old["candidates"]:  # 只接受已有候选的修改，不接受新的图 id
                        e = edits.get(c["id"])
                        if e:
                            c.update(selected=bool(e.get("selected")), zh=str(e.get("zh", ""))[:1000],
                                     en=str(e.get("en", ""))[:1000])
                    picks.save_draft(old)
                    if action == "publish":
                        picks.publish(week)
            except SystemExit as err:
                return self._json(400, {"error": str(err)})
        self._json(200, {"ok": True, "state": self._picks_state(week)})

    # ---------- /admin/ ----------
    def _admin_page(self) -> str:
        s, figs, e = self.db.stats(), self.figs.get(), html.escape
        daily = self.db.daily(90)
        avg = lambda n: round(sum(r[1] for r in daily[-n:]) / max(1, min(n, len(daily))), 1)  # noqa: E731
        rows_d = "".join(f"<tr><td>{d}</td><td>{u}</td><td>{nw}</td><td>{cn}</td><td>{pv}</td></tr>"
                         for d, u, nw, cn, pv in reversed(daily))

        def ts(t):
            iso = datetime.fromtimestamp(t, timezone.utc).isoformat()
            return f'<time datetime="{iso}">{iso[:16]}Z</time>'

        def loc(*parts):
            return e(" · ".join(p for p in parts if p) or "未知")

        rows_src = "".join(f"<tr><td>{e(sname)}</td><td>{nw}</td><td>{u}</td><td>{u7}</td><td>{pv}</td></tr>"
                           for sname, nw, u, u7, pv in self.db.sources(30))
        rows_c = "".join(f"<tr><td>{loc(c)}</td><td>{n}</td><td>{v}</td></tr>" for c, n, v in s["countries"])
        rows_city = "".join(f"<tr><td>{loc(c, r, ci)}</td><td>{n}</td><td>{v}</td></tr>"
                            for c, r, ci, n, v in s["cities"])
        rows_ip = "".join(
            f"<tr><td>{e(ip)}</td><td>{loc(c, r, ci)}</td><td>{n}</td><td>{nv}</td><td>{ts(t0)}</td><td>{ts(t1)}</td>"
            f"<td class=ua>{e((ua or '')[:90])}</td></tr>"
            for ip, c, r, ci, n, t0, t1, nv, ua in s["ips_list"])
        rows_top = "".join(
            f"<tr><td>{n}</td><td><img src='/data/thumbs/{e(f)}_480.webp' loading=lazy></td>"
            f"<td>{e(figs.get(f, {}).get('title', f))}<br><small>{e(f)}</small></td></tr>"
            for f, n in s["top"])
        return f"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8"><meta name="robots" content="noindex">
<title>RoboFig · 访客与投票</title><style>
body{{font:14px/1.5 -apple-system,"PingFang SC",sans-serif;margin:24px;background:#f6f6f4;color:#1c1c1c}}
table{{border-collapse:collapse;background:#fff;margin:8px 0 24px}}td,th{{border:1px solid #e3e3de;padding:4px 8px;text-align:left;vertical-align:top}}
th{{background:#eef1f8}}.kpi{{display:flex;gap:12px}}.kpi div{{background:#fff;border:1px solid #e3e3de;padding:8px 14px;border-radius:6px}}
.kpi b{{display:block;font-size:22px}}.kpi{{flex-wrap:wrap}}
.chart{{position:relative;background:#fff;border:1px solid #e3e3de;border-radius:6px;padding:12px 12px 4px;max-width:960px}}
.chart svg{{display:block;width:100%;height:auto;overflow:visible}}.chart text{{font-size:11px;fill:#6b6b6b}}
.chart .grid{{stroke:#eceae4}}.chart .bar{{fill:#2f5bd3}}.chart .bar.new{{fill:#9db3ec}}.chart .hit{{fill:transparent}}
.chart .hit:hover+.hl,.chart .hl.on{{fill:rgba(47,91,211,.08)}}
#tip{{position:absolute;pointer-events:none;background:#1c1c1c;color:#fff;font-size:12px;padding:6px 9px;border-radius:6px;display:none;white-space:nowrap}}
.legend{{display:flex;gap:14px;font-size:12px;color:#555;margin:2px 0 6px}}.legend i{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}}
details{{margin:6px 0 24px}}img{{width:160px}}.ua{{color:#777;font-size:12px;max-width:360px}}small{{color:#777}}
</style></head><body><h1>RoboFig · 访客与投票</h1>
<p><a href="/admin/picks">→ 每周精选审核</a></p>
<div class="kpi"><div><b>{s['views']}</b>页面打开次数</div><div><b>{s['ips']}</b>独立 IP</div>
<div><b>{s['votes']}</b>总票数</div><div><b>{s['voters']}</b>投票 IP</div></div>
<h2>每日独立访客</h2>
<div class="kpi"><div><b>{daily[-1][1]}</b>今日独立访客</div><div><b>{avg(7)}</b>近 7 天日均</div>
<div><b>{avg(30)}</b>近 30 天日均</div><div><b>{max(r[1] for r in daily)}</b>单日最高</div></div>
<div class="chart" style="margin-top:12px"><div class="legend"><span><i style="background:#2f5bd3"></i>回访访客</span><span><i style="background:#9db3ec"></i>新访客（首次出现）</span></div>
<svg id="dchart" role="img" aria-label="每日独立访客柱状图"></svg><div id="tip"></div></div>
<p><small>按北京时间分天；已排除爬虫、脚本和无头浏览器；独立访客按 IP 计。最近 90 天。</small></p>
<details><summary>查看每日数据表</summary><table><tr><th>日期</th><th>独立访客</th><th>新访客</th><th>中国访客</th><th>打开次数</th></tr>{rows_d}</table></details>
<h2>来源渠道（近 30 天）</h2><table><tr><th>来源</th><th>带来的新访客</th><th>独立访客</th><th>近 7 天独立访客</th><th>打开次数</th></tr>{rows_src}</table>
<p><small>发到各平台的链接请带上 <code>?ref=渠道名</code>，例如 <code>https://fig.leanrobo.com/?ref=xhs</code>、<code>?ref=wechat</code>、<code>?ref=x</code>（微信、小红书 App 内打开通常不带来源信息）。
没带 ref 时按来源网站域名归类；direct = 直接输入网址或 App 内打开；unknown = 统计上线前的旧记录。已排除爬虫和站内跳转。</small></p>
<h2>按国家 / 地区</h2><table><tr><th>国家 / 地区</th><th>独立 IP</th><th>打开次数</th></tr>{rows_c}</table>
<h2>按城市（前 50）</h2><table><tr><th>城市</th><th>独立 IP</th><th>打开次数</th></tr>{rows_city}</table>
<h2>最受欢迎的图（前 50）</h2><table><tr><th>票数</th><th>图</th><th>论文</th></tr>{rows_top}</table>
<h2>最近访客（前 200 个 IP）</h2><table><tr><th>IP</th><th>位置</th><th>打开次数</th><th>投票数</th><th>首次</th><th>最近</th><th>浏览器</th></tr>{rows_ip}</table>
<p><small>时间已换算为你的本地时区。IP 地理位置来自 <a href="https://db-ip.com">IP Geolocation by DB-IP</a>（本地数据库，城市级仅供参考）。</small></p>
<script>const DAILY={json.dumps(daily)};
(function(){{
  const svg=document.getElementById('dchart'),tip=document.getElementById('tip'),N=DAILY.length;
  const W=900,H=240,L=34,R=8,T=8,B=24,pw=W-L-R,ph=H-T-B,SLOTS=Math.max(N,30),PAD=SLOTS-N;
  svg.setAttribute('viewBox',`0 0 ${{W}} ${{H}}`);
  const mx=Math.max(1,...DAILY.map(r=>r[1]));
  const step=Math.max(1,Math.ceil(mx/4/Math.pow(10,Math.floor(Math.log10(mx/4||1))))*Math.pow(10,Math.floor(Math.log10(mx/4||1))));
  const top=Math.ceil(mx/step)*step,y=v=>T+ph-v/top*ph,bw=pw/SLOTS,gap=Math.min(2,bw*.2);
  let o='';
  for(let v=0;v<=top;v+=step)o+=`<line class="grid" x1="${{L}}" x2="${{W-R}}" y1="${{y(v)}}" y2="${{y(v)}}"/><text x="${{L-6}}" y="${{y(v)+4}}" text-anchor="end">${{v}}</text>`;
  const every=Math.ceil(N/8);
  DAILY.forEach((r,i)=>{{
    const [d,u,nw]=r,x=L+(i+PAD)*bw,w=Math.max(1,bw-gap),old=u-nw,rr=Math.min(4,w/2);
    o+=`<rect class="hit" data-i="${{i}}" x="${{x}}" y="${{T}}" width="${{bw}}" height="${{ph}}"/><rect class="hl" x="${{x}}" y="${{T}}" width="${{bw}}" height="${{ph}}" fill="transparent" pointer-events="none"/>`;
    if(old>0)o+=`<rect class="bar" x="${{x+gap/2}}" y="${{y(old)}}" width="${{w}}" height="${{ph-(y(old)-T)}}" pointer-events="none" ${{nw?'':`rx="${{rr}}"`}}/>`;
    if(nw>0){{const y0=y(u),h=y(old)-y0-(old>0?2:0);o+=`<rect class="bar new" x="${{x+gap/2}}" y="${{y0}}" width="${{w}}" height="${{Math.max(0,h)}}" rx="${{rr}}" pointer-events="none"/>`}}
    if(i%every===0||i===N-1)o+=`<text x="${{x+bw/2}}" y="${{H-6}}" text-anchor="middle">${{d.slice(5)}}</text>`;
  }});
  o+=`<line x1="${{L}}" x2="${{W-R}}" y1="${{y(0)}}" y2="${{y(0)}}" stroke="#bdbab2"/>`;
  svg.innerHTML=o;
  svg.addEventListener('mousemove',e=>{{
    const t=e.target.closest('.hit');if(!t){{tip.style.display='none';return}}
    const [d,u,nw,cn,pv]=DAILY[+t.dataset.i],box=svg.parentNode.getBoundingClientRect();
    tip.innerHTML=`<b>${{d}}</b><br>独立访客 ${{u}}（新 ${{nw}}）<br>中国 ${{cn}} · 打开 ${{pv}} 次`;
    tip.style.display='block';
    let lx=e.clientX-box.left+12;if(lx+tip.offsetWidth>box.width)lx-=tip.offsetWidth+24;
    tip.style.left=lx+'px';tip.style.top=(e.clientY-box.top-10)+'px';
  }});
  svg.addEventListener('mouseleave',()=>tip.style.display='none');
}})();
document.querySelectorAll('time').forEach(t=>t.textContent=new Date(t.getAttribute('datetime')).toLocaleString())</script>
</body></html>"""


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):  # 扫描器的明文 HTTP / 坏握手：只记一行
        print(f"[serve] bad request from {client_address[0]}: {sys.exc_info()[1]!s:.80}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--public", action="store_true", help="浏览与投票不要密码（/admin/ 仍要）")
    ap.add_argument("--domain", help="使用该域名的 Let's Encrypt 证书（否则用自签名证书）")
    ap.add_argument("--proxy", action="store_true", help="在 Nginx 后面：明文 HTTP、只听 127.0.0.1，TLS 由 Nginx 做")
    a = ap.parse_args()
    Handler.proxied = a.proxy
    Handler.public = a.public
    Handler.expected = b"Basic " + base64.b64encode(load_auth().encode())
    Handler.db = SiteDB()
    if a.proxy:
        srv = Server(("127.0.0.1", a.port), Handler)
        print(f"[serve] http://127.0.0.1:{a.port}/site/ behind nginx ({'public' if a.public else 'auth'})", flush=True)
        srv.serve_forever()
        return
    if a.domain:
        crt, key = LE_LIVE / a.domain / "fullchain.pem", LE_LIVE / a.domain / "privkey.pem"
    else:
        crt, key = ensure_cert()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(crt, key)
    srv = Server((a.host, a.port), Handler)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)  # 握手放到各自线程里
    print(f"[serve] https://{a.host}:{a.port}/site/  ({'public' if a.public else f'auth: {AUTH_FILE}'})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
