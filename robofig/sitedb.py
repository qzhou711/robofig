"""浏览站的访客记录与投票。

存储：data/meta/site.db（SQLite）
  visits(ts, ip, country, region, city, path, ua, src)   每次打开浏览页记一条；src = 来源渠道（见 source()）
  votes(fig, voter, ip, ts)  主键 (fig, voter)：voter 是浏览器 Cookie 里的随机 id
投票规则（防刷又不误伤共用 IP 的实验室 / 校园网）：
  - 同一浏览器对同一张图最多一票，再点一次取消；
  - 同一 IP 对同一张图最多 PER_IP_PER_FIG 票（清 Cookie 也刷不上去）；
  - 同一 IP 每 24 小时最多 PER_IP_PER_DAY 票。
IP 地理位置：data/geoip/dbip-city-lite.mmdb（DB-IP Lite，CC BY 4.0，本地查询，不把访客 IP 发给第三方）
  更新：bash scripts/update_geoip.sh（每月一次即可）
"""
from __future__ import annotations

import sqlite3
import threading
import time

from .common import DATA, META

DB_PATH = META / "site.db"
GEO_PATH = DATA / "geoip" / "dbip-city-lite.mmdb"
PER_IP_PER_FIG = 5
PER_IP_PER_DAY = 300


def _name(d: dict | None) -> str:
    names = (d or {}).get("names", {})
    return names.get("zh-CN") or names.get("en") or ""


class SiteDB:
    def __init__(self, path=DB_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.conn.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS visits(ts REAL, ip TEXT, country TEXT, region TEXT, city TEXT,
                                              path TEXT, ua TEXT);
            CREATE INDEX IF NOT EXISTS visits_ts ON visits(ts);
        """)
        if "src" not in [r[1] for r in self.conn.execute("PRAGMA table_info(visits)")]:
            self.conn.execute("ALTER TABLE visits ADD COLUMN src TEXT")
        cols = [r[1] for r in self.conn.execute("PRAGMA table_info(votes)")]
        if cols and "voter" not in cols:  # 旧版按 IP 计票：迁移，voter 记为 ip:<IP>
            self.conn.executescript("""
                ALTER TABLE votes RENAME TO votes_old;
                CREATE TABLE votes(fig TEXT, voter TEXT, ip TEXT, ts REAL, PRIMARY KEY(fig, voter));
                INSERT INTO votes SELECT fig, 'ip:' || ip, ip, ts FROM votes_old;
                DROP TABLE votes_old;
            """)
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS votes(fig TEXT, voter TEXT, ip TEXT, ts REAL, PRIMARY KEY(fig, voter));
            CREATE INDEX IF NOT EXISTS votes_ip ON votes(ip, ts);
        """)
        self.geo = None
        if GEO_PATH.exists():
            import maxminddb
            self.geo = maxminddb.open_database(str(GEO_PATH))
        self._geo_cache: dict[str, tuple[str, str, str]] = {}

    def locate(self, ip: str) -> tuple[str, str, str]:
        if ip not in self._geo_cache:
            d = {}
            if self.geo:
                try:
                    d = self.geo.get(ip) or {}
                except ValueError:
                    d = {}
            subs = d.get("subdivisions") or [{}]
            self._geo_cache[ip] = (_name(d.get("country")), _name(subs[0]), _name(d.get("city")))
        return self._geo_cache[ip]

    def country_code(self, ip: str) -> str:
        """两位国家代码（如 CN、US），查不到返回空串。只在本地库里查。"""
        if not self.geo:
            return ""
        try:
            return ((self.geo.get(ip) or {}).get("country") or {}).get("iso_code", "") or ""
        except ValueError:
            return ""

    def visit(self, ip: str, path: str, ua: str, src: str = "") -> None:
        loc = self.locate(ip)
        with self.lock:
            self.conn.execute("INSERT INTO visits VALUES (?,?,?,?,?,?,?,?)",
                              (time.time(), ip, *loc, path[:200], ua[:300], src[:40]))
            self.conn.commit()

    def counts(self) -> dict[str, int]:
        with self.lock:
            return dict(self.conn.execute("SELECT fig, COUNT(*) FROM votes GROUP BY fig"))

    def mine(self, voter: str) -> list[str]:
        with self.lock:
            return [r[0] for r in self.conn.execute("SELECT fig FROM votes WHERE voter=?", (voter,))]

    def toggle(self, fig: str, voter: str, ip: str) -> tuple[bool, int, str]:
        """投票 / 取消投票，返回 (现在是否已投, 该图总票数, 被拒原因或空串)。"""
        q = lambda sql, *a: self.conn.execute(sql, a).fetchone()[0]  # noqa: E731
        err = ""
        with self.lock:
            voted = self.conn.execute("DELETE FROM votes WHERE fig=? AND voter=?", (fig, voter)).rowcount == 0
            if voted:
                if q("SELECT COUNT(*) FROM votes WHERE fig=? AND ip=?", fig, ip) >= PER_IP_PER_FIG:
                    voted, err = False, "per_ip_fig"
                elif q("SELECT COUNT(*) FROM votes WHERE ip=? AND ts>?", ip, time.time() - 86400) >= PER_IP_PER_DAY:
                    voted, err = False, "per_ip_day"
                else:
                    self.conn.execute("INSERT INTO votes VALUES (?,?,?,?)", (fig, voter, ip, time.time()))
            self.conn.commit()
            n = q("SELECT COUNT(*) FROM votes WHERE fig=?", fig)
        return voted, n, err

    def sources(self, days: int = 30) -> list[tuple]:
        """[(来源, 带来的新访客, 独立访客, 近 7 天独立访客, 打开次数)]，排除爬虫和站内跳转。
        新访客：这个 IP 第一次出现时的来源（首次触达），用来比较各渠道拉新的效果。"""
        human = " AND ".join("lower(coalesce(ua,'')) NOT LIKE ?" for _ in self.BOT_UA)
        args = [f"%{w}%" for w in self.BOT_UA]
        t0, t7 = time.time() - days * 86400, time.time() - 7 * 86400
        sql = f"""
            WITH h AS (SELECT ts, ip, coalesce(nullif(src, ''), 'unknown') AS s FROM visits WHERE {human}),
                 first AS (SELECT ip, s FROM h WHERE ts = (SELECT MIN(ts) FROM h h2 WHERE h2.ip = h.ip))
            SELECT h.s, (SELECT COUNT(DISTINCT ip) FROM first f WHERE f.s = h.s AND f.ip IN
                           (SELECT ip FROM h WHERE ts > {t0} GROUP BY ip HAVING MIN(ts) > {t0})),
                   COUNT(DISTINCT h.ip), COUNT(DISTINCT CASE WHEN h.ts > {t7} THEN h.ip END), COUNT(*)
            FROM h WHERE h.ts > {t0} AND h.s != 'internal' GROUP BY h.s ORDER BY 2 DESC, 3 DESC"""
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    BOT_UA = ("bot", "spider", "crawl", "headless", "python", "curl", "wget", "go-http", "scan", "preview")
    TZ_OFFSET = 8 * 3600  # 按北京时间切分"天"

    def daily(self, days: int = 90) -> list[tuple]:
        """[(day, 独立访客, 新访客, 中国访客, 打开次数)]，排除爬虫/脚本，连续日期（无访问补 0）。"""
        human = " AND ".join("lower(coalesce(ua,'')) NOT LIKE ?" for _ in self.BOT_UA)
        args = [f"%{w}%" for w in self.BOT_UA]
        off = self.TZ_OFFSET
        sql = f"""
            WITH h AS (SELECT ip, country, date(ts + {off}, 'unixepoch') AS d FROM visits WHERE {human}),
                 first AS (SELECT ip, MIN(d) AS d0 FROM h GROUP BY ip)
            SELECT h.d, COUNT(DISTINCT h.ip),
                   COUNT(DISTINCT CASE WHEN first.d0 = h.d THEN h.ip END),
                   COUNT(DISTINCT CASE WHEN h.country IN ('中国','China') THEN h.ip END),
                   COUNT(*)
            FROM h JOIN first USING(ip)
            WHERE h.d > date('now', '{off} seconds', '-{days} days')
            GROUP BY h.d ORDER BY h.d"""
        with self.lock:
            rows = {r[0]: r for r in self.conn.execute(sql, args)}
        from datetime import date, timedelta, datetime, timezone
        today = datetime.fromtimestamp(time.time() + off, timezone.utc).date()
        start = min([date.fromisoformat(d) for d in rows] + [today])
        start = max(start, today - timedelta(days=days - 1))
        out, d = [], start
        while d <= today:
            k = d.isoformat()
            out.append(rows.get(k, (k, 0, 0, 0, 0)))
            d += timedelta(days=1)
        return out

    def stats(self) -> dict:
        q = lambda sql, *a: self.conn.execute(sql, a).fetchall()  # noqa: E731
        with self.lock:
            return {
                "views": q("SELECT COUNT(*) FROM visits")[0][0],
                "ips": q("SELECT COUNT(DISTINCT ip) FROM visits")[0][0],
                "voters": q("SELECT COUNT(DISTINCT voter) FROM votes")[0][0],
                "votes": q("SELECT COUNT(*) FROM votes")[0][0],
                "countries": q("SELECT country, COUNT(DISTINCT ip), COUNT(*) FROM visits "
                               "GROUP BY country ORDER BY 2 DESC"),
                "cities": q("SELECT country, region, city, COUNT(DISTINCT ip), COUNT(*) FROM visits "
                            "GROUP BY country, region, city ORDER BY 4 DESC LIMIT 50"),
                "ips_list": q("SELECT ip, country, region, city, COUNT(*), MIN(ts), MAX(ts), "
                              "(SELECT COUNT(*) FROM votes v WHERE v.ip=visits.ip), MAX(ua) "
                              "FROM visits GROUP BY ip ORDER BY MAX(ts) DESC LIMIT 200"),
                "top": q("SELECT fig, COUNT(*) FROM votes GROUP BY fig ORDER BY 2 DESC LIMIT 50"),
            }


# 来源渠道：优先用链接里的 ?ref=xxx（微信、小红书等 App 内打开通常没有 Referer），其次按 Referer 的域名归类
REF_HOSTS = [("x", ("t.co", "x.com", "twitter.com")), ("xhs", ("xiaohongshu.com", "xhslink.com")),
             ("wechat", ("weixin.qq.com", "wx.qq.com")), ("zhihu", ("zhihu.com",)), ("github", ("github.com",)),
             ("reddit", ("reddit.com",)), ("hn", ("news.ycombinator.com",)), ("linkedin", ("linkedin.com", "lnkd.in")),
             ("bsky", ("bsky.app",)), ("bilibili", ("bilibili.com", "b23.tv")), ("weibo", ("weibo.com", "weibo.cn")),
             ("google", ("google.",)), ("bing", ("bing.com",)), ("baidu", ("baidu.com",)), ("duckduckgo", ("duckduckgo.com",))]


def source(ref_param: str, referer: str, own_host: str) -> str:
    import re
    from urllib.parse import urlsplit
    r = (ref_param or "").strip().lower()
    if re.fullmatch(r"[a-z0-9_.-]{1,30}", r):
        return r
    host = (urlsplit(referer).hostname or "").lower() if referer else ""
    if not host:
        return "direct"
    if own_host and (host == own_host or host.endswith("." + own_host)):
        return "internal"
    for name, pats in REF_HOSTS:
        if any(host == p or host.endswith("." + p) or (p.endswith(".") and (host.startswith(p) or ("." + p) in host))
               for p in pats):
            return name
    return host[:40]
