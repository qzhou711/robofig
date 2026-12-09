"""浏览服务（HTTPS）：浏览页 + 投票 + 访客统计。不暴露 PDF 和代码。

开放内容：
    /site/  /data/figures/  /data/thumbs/   浏览页与图片（--public 时无需密码）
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
import json
import posixpath
import re
import secrets
import ssl
import subprocess
import sys
import time
import urllib.parse
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from robofig.common import FIGURES_INDEX, read_jsonl  # noqa: E402
from robofig.sitedb import SiteDB  # noqa: E402

AUTH_FILE = ROOT / "config" / "serve_auth.txt"
TLS_DIR = ROOT / "config" / "serve_tls"
LE_LIVE = Path.home() / ".local/share/letsencrypt/config/live"  # scripts/cert.sh 的输出位置
ALLOWED = ("/site/", "/data/figures/", "/data/thumbs/")
PAGE_PATHS = ("/site/", "/site/index.html")  # 记为一次访问的路径
MAX_FAILS = 10  # 同一 IP 10 分钟内密码错误次数上限
MAX_VOTES_PER_MIN = 30  # 同一 IP 每分钟投票 / 取消次数上限
VOTER_COOKIE = "rf_vid"  # 浏览器投票 id（随机，HttpOnly）
VOTER_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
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
    @property
    def ip(self) -> str:
        return self.client_address[0]

    def end_headers(self):  # 不让搜索引擎收录、不让别的网站嵌入；图片可缓存
        self.send_header("X-Robots-Tag", "noindex, nofollow, noimageindex")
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
        """HTML 页面：浏览器支持时 gzip 压缩（1MB 的浏览页压到约 1/6）。返回 False 表示交给静态处理。"""
        f = ROOT / path.lstrip("/")
        if f.is_dir():
            f = f / "index.html"
        if f.suffix != ".html" or not f.is_file() or "gzip" not in self.headers.get("Accept-Encoding", ""):
            return False
        m = f.stat().st_mtime
        if GZIP_CACHE.get(path, (0,))[0] != m:
            GZIP_CACHE[path] = (m, gzip.compress(f.read_bytes(), 6))
        self._send(200, GZIP_CACHE[path][1], "text/html; charset=utf-8",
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
                self._send(200, self._admin_page().encode(), "text/html; charset=utf-8")
            return False
        if not self.public and not self._password_ok():
            self._ask_password()
            return False
        if raw == "/api/votes":
            self._json(200, {"counts": self.db.counts(), "mine": self.db.mine(self._voter())})
            return False
        if raw in ("/", "/site"):
            self._send(302, b"", "text/plain", {"Location": "/site/"})
            return False
        if not (path + "/").startswith(ALLOWED) or "/." in path:
            self.send_error(404)
            return False
        if raw in PAGE_PATHS:
            self.db.visit(self.ip, raw, self.headers.get("User-Agent", ""))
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

    # ---------- /admin/ ----------
    def _admin_page(self) -> str:
        s, figs, e = self.db.stats(), self.figs.get(), html.escape

        def ts(t):
            iso = datetime.fromtimestamp(t, timezone.utc).isoformat()
            return f'<time datetime="{iso}">{iso[:16]}Z</time>'

        def loc(*parts):
            return e(" · ".join(p for p in parts if p) or "未知")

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
.kpi b{{display:block;font-size:22px}}img{{width:160px}}.ua{{color:#777;font-size:12px;max-width:360px}}small{{color:#777}}
</style></head><body><h1>RoboFig · 访客与投票</h1>
<div class="kpi"><div><b>{s['views']}</b>页面打开次数</div><div><b>{s['ips']}</b>独立 IP</div>
<div><b>{s['votes']}</b>总票数</div><div><b>{s['voters']}</b>投票 IP</div></div>
<h2>按国家 / 地区</h2><table><tr><th>国家 / 地区</th><th>独立 IP</th><th>打开次数</th></tr>{rows_c}</table>
<h2>按城市（前 50）</h2><table><tr><th>城市</th><th>独立 IP</th><th>打开次数</th></tr>{rows_city}</table>
<h2>最受欢迎的图（前 50）</h2><table><tr><th>票数</th><th>图</th><th>论文</th></tr>{rows_top}</table>
<h2>最近访客（前 200 个 IP）</h2><table><tr><th>IP</th><th>位置</th><th>打开次数</th><th>投票数</th><th>首次</th><th>最近</th><th>浏览器</th></tr>{rows_ip}</table>
<p><small>时间已换算为你的本地时区。IP 地理位置来自 <a href="https://db-ip.com">IP Geolocation by DB-IP</a>（本地数据库，城市级仅供参考）。</small></p>
<script>document.querySelectorAll('time').forEach(t=>t.textContent=new Date(t.getAttribute('datetime')).toLocaleString())</script>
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
    a = ap.parse_args()
    Handler.public = a.public
    Handler.expected = b"Basic " + base64.b64encode(load_auth().encode())
    Handler.db = SiteDB()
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
