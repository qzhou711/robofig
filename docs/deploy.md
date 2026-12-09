# Deploying the site

This is how the live site (https://fig.leanrobo.com) runs on a single small VM (2-core ARM, Ubuntu).
Adjust the domain in `scripts/web.sh` (or set `ROBOFIG_DOMAIN`).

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

Certificates live in `~/.local/share/letsencrypt/`. `scripts/cert.sh renew` renews when due and restarts the site.

Without `--domain`, `scripts/serve.py` falls back to a self-signed certificate.

## 3. Run the server

```bash
bash scripts/web.sh start|stop|restart     # logs: logs/serve.log
```

- Serves only `site/`, `data/figures/` and `data/thumbs/` (PDFs and code are never exposed).
- Pages are gzip-compressed; images are cached by browsers for 7 days.
- `--public` (used by `web.sh`): browsing and voting need no password. `/admin/` always requires the password
  in `config/serve_auth.txt` (generated on first run, not in git).

Listen on 443 without root by redirecting it to 8000:

```bash
sudo iptables -t nat -A PREROUTING -p tcp --dport 443 -j REDIRECT --to-ports 8000
sudo iptables -I INPUT 5 -p tcp -m state --state NEW -m tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

On Oracle Cloud also add an ingress rule for TCP 443 in the subnet's security list.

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
