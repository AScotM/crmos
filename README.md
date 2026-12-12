# CRMOS 3.0.1 — Lunar Workspace

Private self-hosted contact management. Target: Python 3.12+, Linux. GPLv3.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
umask 077
python app.py
```

Open http://127.0.0.1:8000/register to create the first account. On first launch, CRMOS automatically creates a persistent random session key next to the database (default `contacts.db.session-key`, mode 0600). Keep the database directory private and back up the key securely. An explicitly supplied `CRMOS_SECRET_KEY` takes precedence. Existing deployments should retain their previous key to preserve sessions. Never commit keys or databases to Git. Additional registration is disabled by default; set CRMOS_REGISTRATION=1 only when desired.

## Migration

Stop the old application and back up the SQLite database using SQLite's `.backup` command. Copy the backup to a private working directory and set CRMOS_DATABASE to its path. Startup adds contact columns and activity/follow-up tables, removes orphaned and duplicate category records (retaining the lowest ID), and enables foreign keys and WAL. Test the copy before replacing any live database. Existing password hashes remain unchanged. Back up regularly; do not copy a live WAL database using plain cp.

## Production

Use a dedicated unprivileged service account, private database directory and persistent secret. Set CRMOS_HTTPS=1 when HTTPS is enabled. Run `gunicorn --bind 127.0.0.1:8000 'app:create_app()'` behind an HTTPS Apache virtual host with mod_proxy and mod_proxy_http enabled. Example directives inside that host:

```apache
ProxyPass / http://127.0.0.1:8000/
ProxyPassReverse / http://127.0.0.1:8000/
```

On SELinux systems consult local policy for proxy connections. The login limiter uses the direct peer IP, so a reverse proxy shares one bucket unless a trusted proxy configuration is added. Do not trust arbitrary forwarded headers.

## Tests

`python -m unittest discover -s tests -v`

## Scope

Local CSS, no CDN. CSV and JSON contact exports; CSV formula prefixes are escaped. Follow-ups are stored tasks, not notification delivery. Bootstrap, vCard, imports, category editing/deletion and automated backups are future work.
