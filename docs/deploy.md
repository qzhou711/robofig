# Deploying the site

This is how the live site (https://fig.leanrobo.com) runs on a single small VM (2-core ARM, Ubuntu).
Nginx terminates TLS on 443 and proxies to `scripts/serve.py`, which listens on 127.0.0.1:8000 only.
Adjust the domain in `config/nginx/robofig.conf`.

## 1. Build the content

```bash
.venv/bin/python -m robofig all        # collect → download → extract → thumbs → gallery
.venv/bin/python -m robofig topics
.venv/bin/python -m robofig gallery    # re-run whenever tags/topics change
```

Edit `config/site.yaml` to set the site name, GitHub repository URL and an optional contact e-mail
(shown on the About page).

## 2. TLS certificate (Let's Encrypt via Cloudflare DNS)

No root and no port 80 needed. Create a Cloudflare API token with **Edit zone DNS** on your zone only, then:

```bash
mkdir -p ~/.secrets && echo "dns_cloudflare_api_token = <token>" > ~/.secrets/cloudflare.ini && chmod 600 ~/.secrets/cloudflare.ini
sudo apt install certbot python3-certbot-dns-cloudflare
bash scripts/cert.sh issue fig.example.com
```

Certificates live in `~/.local/share/letsencrypt/`. `scripts/cert.sh renew` renews when due and reloads Nginx.

## 3. Run the server (Nginx in front)

```bash
bash scripts/nginx_setup.sh                 # install nginx + acl, copy config/nginx/*.conf, test, reload
bash scripts/web.sh start|stop|restart      # serve.py --public --proxy on 127.0.0.1:8000; logs: logs/serve.log
```

Only TCP 22 and 443 are open (iptables, saved with `netfilter-persistent save`; on Oracle Cloud also add an
ingress rule for TCP 443 in the subnet's security list). Nginx (`config/nginx/robofig.conf`) does:

- TLS (HTTP/2) with the Let's Encrypt certificate; slow-client timeouts against slowloris; 30 connections per IP.
- Rate limits per IP: pages 60/min, grid thumbnails 20/s (served straight from disk), large images and
  original PNGs 2/s (proxied; `serve.py` also caps them at 600 and 60 per IP per day), API 5/s. Over-limit → 429.
- Blocks requests with no User-Agent, common scraping libraries/headless browsers and AI/SEO crawlers (403);
  link-preview bots are allowed so share cards still work.
- Hotlink protection for images (other sites cannot embed them); `X-Robots-Tag: noindex`; `robots.txt` disallows all.

`serve.py` serves only `site/`, `data/figures/` and `data/thumbs/` (PDFs and code are never exposed), gzips pages,
and in `--proxy` mode takes the visitor IP from `X-Real-IP` set by Nginx. `/admin/` always requires the password
in `config/serve_auth.txt` (generated on first run, not in git). Without `--proxy`, `serve.py` can still serve
HTTPS on its own (`--domain`, or a self-signed certificate).

## 4. Votes and visitor statistics

- `data/meta/site.db` (SQLite): `visits` (time, IP, location, path, user agent) and `votes` (figure, voter, IP, time).
- Votes: one per browser (random HttpOnly cookie) per figure, click again to undo; at most 5 votes per IP per figure
  and 300 per IP per day; 30 vote actions per IP per minute. See `robofig/sitedb.py`.
- IP locations come from a local [DB-IP](https://db-ip.com) Lite database (CC BY 4.0); visitor IPs are never sent to
  a third party. Update monthly with `bash scripts/update_geoip.sh`.

## 5. Cron

```
17 4 * * *  cd ~/research/robofig && bash scripts/cert.sh renew >> logs/cert.log 2>&1
30 5 3 * *  cd ~/research/robofig && bash scripts/update_geoip.sh >> logs/geoip.log 2>&1
@reboot sleep 20 && cd ~/research/robofig && bash scripts/web.sh start >> logs/serve.log 2>&1
```
