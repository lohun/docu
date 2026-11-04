# Installation (bare metal)

**Audience:** operators
**Last verified:** 2026-11-04

This guide installs `docu` on a dedicated Linux server with systemd, Nginx, and PostgreSQL. It assumes Ubuntu 24.04/Debian 13 or a compatible distribution, a non-root sudo user, and a DNS name such as `api.example.com`.

For a container platform, you must supply your own image and process supervision; none is included. For a local trial, use [Getting started](getting-started.md).

## 1. Decisions before you start

| Decision | Recommendation |
|---|---|
| Database | Local PostgreSQL for a self-contained install; Supabase for managed backups and pooling |
| Snapshot storage | Local disk on a backed-up volume, or Cloudinary |
| LLM key | Encrypted `DOCVERSION_NVIDIA_API_KEY_ENCRYPTED` with a Fernet master key |
| TLS | Nginx plus certbot |
| Workers | **One** Uvicorn worker until source locks and rate limits become shared |
| Scheduler | Do not plan on it; no entrypoint exists |

The single-worker recommendation is important: run locks, the LLM queue, and slowapi counters are in-process. Multiple workers can run the same source concurrently and multiply the effective LLM rate.

## 2. Install OS packages

Update the system:

```bash
sudo apt-get update
sudo apt-get upgrade -y
```

Install build and runtime packages:

```bash
sudo apt-get install -y \
  build-essential libpq-dev libssl-dev libffi-dev \
  git curl ca-certificates \
  nginx certbot python3-certbot-nginx \
  postgresql-client
```

Python 3.13 is required.

- Debian 13 includes `python3.13` and `python3.13-venv`.
- Ubuntu 24.04 ships Python 3.12. Use the deadsnakes PPA or build Python 3.13 from source, then install the matching `venv` package.

On Debian 13:

```bash
sudo apt-get install -y python3.13 python3.13-venv python3.13-dev
```

Verify:

```bash
python3.13 --version
```

## 3. Create the service account and directories

```bash
sudo useradd --system --create-home --home-dir /opt/docversion \
  --shell /usr/sbin/nologin docversion

sudo install -d -o root -g docversion -m 750 /etc/docversion
sudo install -d -o docversion -g docversion -m 750 /var/lib/docversion
sudo install -d -o docversion -g docversion -m 750 /var/lib/docversion/snapshots
sudo install -d -o docversion -g docversion -m 750 /var/lib/docversion/git-exports
sudo install -d -o docversion -g docversion -m 750 /var/lib/docversion/backups
```

The service account has no login shell. Administration is done through `sudo -u docversion`.

## 4. Install the application

```bash
sudo -u docversion git clone https://github.com/lohun/docu.git /opt/docversion
```

If `/opt/docversion` is not empty, clone elsewhere and copy the repository contents into it, preserving ownership by `docversion`.

Create the virtual environment and install dependencies:

```bash
sudo -u docversion python3.13 -m venv /opt/docversion/venv
sudo -u docversion /opt/docversion/venv/bin/pip install --upgrade pip
sudo -u docversion /opt/docversion/venv/bin/pip install -r /opt/docversion/requirements.txt
```

Install Playwright Chromium for JavaScript-rendered pages:

```bash
sudo /opt/docversion/venv/bin/python -m playwright install-deps chromium
sudo -u docversion /opt/docversion/venv/bin/python -m playwright install chromium
```

The OS dependency step is only needed once per host. Without Chromium, the scraper falls back to HTTP and may miss client-rendered content.

## 5. Create the database

### Option A: local PostgreSQL

Install the server if it is not already present:

```bash
sudo apt-get install -y postgresql
```

Create a role and database. Replace the password:

```bash
sudo -u postgres psql -c "CREATE ROLE docversion LOGIN PASSWORD 'CHANGE-ME';"
sudo -u postgres createdb -O docversion docversion
```

Test:

```bash
psql "postgresql://docversion:CHANGE-ME@127.0.0.1:5432/docversion" -c "SELECT version();"
```

### Option B: Supabase

1. Create a project.
2. Copy the **session pooler** connection string, not the transaction pooler.
3. Convert the scheme to `postgresql+asyncpg://`.
4. Set `DOCVERSION_DATABASE_SSLMODE=require`.

```dotenv
DOCVERSION_DATABASE_URL=postgresql+asyncpg://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
DOCVERSION_DATABASE_SSLMODE=require
```

URL-encode the password. The transaction pooler on port `6543` is not recommended with asyncpg because of prepared statements.

## 6. Configure the environment

Copy the example and edit it:

```bash
sudo install -m 640 -o root -g docversion \
  /opt/docversion/.env.example /etc/docversion/.env
sudo editor /etc/docversion/.env
```

Minimum production values:

```dotenv
DOCVERSION_ENVIRONMENT=production
DOCVERSION_DEBUG=false
DOCVERSION_LOG_LEVEL=INFO

DOCVERSION_DATABASE_URL=postgresql+asyncpg://docversion:CHANGE-ME@127.0.0.1:5432/docversion
DOCVERSION_DATABASE_SSLMODE=
DOCVERSION_DATABASE_POOL_SIZE=5
DOCVERSION_DATABASE_MAX_OVERFLOW=10

DOCVERSION_JWT_SECRET_KEY=<output of openssl rand -hex 32>
DOCVERSION_JWT_ISSUER=docversion-api
DOCVERSION_JWT_AUDIENCE=docversion-app

DOCVERSION_COOKIE_SECURE=true
DOCVERSION_COOKIE_SAMESITE=none
DOCVERSION_CORS_ORIGINS=https://admin.example.com

DOCVERSION_MAIL_FROM=noreply@example.com
DOCVERSION_FRONTEND_URL=https://admin.example.com
DOCVERSION_SMTP_HOST=smtp-relay.brevo.com
DOCVERSION_SMTP_PORT=587
DOCVERSION_SMTP_USERNAME=<smtp-user>
DOCVERSION_SMTP_PASSWORD=<smtp-password>

DOCVERSION_SNAPSHOT_STORAGE_DIR=/var/lib/docversion/snapshots
DOCVERSION_GIT_EXPORT_BASE_DIR=/var/lib/docversion/git-exports
DOCVERSION_STORAGE_BACKEND=local

DOCVERSION_FERNET_MASTER_KEY=<fernet key>
DOCVERSION_NVIDIA_API_KEY_ENCRYPTED=<ciphertext>
DOCVERSION_NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1
DOCVERSION_NVIDIA_MODEL=meta/llama-3.3-70b-instruct
DOCVERSION_LLM_CALL_TIMEOUT_SECONDS=60
```

Generate the JWT secret and Fernet key:

```bash
openssl rand -hex 32
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

The second command needs `cryptography`; run it with the venv Python:

```bash
/opt/docversion/venv/bin/python -c \
  "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

See [Configuration](configuration.md) for the full variable reference and encryption steps.

## 7. Apply migrations

Run Alembic as the service account from the repository root:

```bash
sudo -u docversion sh -c \
  'cd /opt/docversion && DOCVERSION_ENV_FILE=/etc/docversion/.env venv/bin/alembic upgrade head'
```

Confirm the current revision:

```bash
sudo -u docversion sh -c \
  'cd /opt/docversion && DOCVERSION_ENV_FILE=/etc/docversion/.env venv/bin/alembic current'
```

Do not start the API against an unmigrated database.

## 8. Install the systemd unit

Create `/etc/systemd/system/docversion.service`:

```ini
[Unit]
Description=docu API
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=docversion
Group=docversion
WorkingDirectory=/opt/docversion
Environment=DOCVERSION_ENV_FILE=/etc/docversion/.env
ExecStart=/opt/docversion/venv/bin/uvicorn app.main:app \
  --host 127.0.0.1 \
  --port 8000 \
  --workers 1 \
  --proxy-headers \
  --forwarded-allow-ips=127.0.0.1
Restart=on-failure
RestartSec=5
TimeoutStopSec=60

[Install]
WantedBy=multi-user.target
```

Notes:

- `--proxy-headers` and `--forwarded-allow-ips` make client IP rate limiting see the real client behind Nginx.
- Keep `--workers 1`. See the warning at the top of this page.
- No `EnvironmentFile=` is needed: the application loads `/etc/docversion/.env` itself. If you add one, keep the `Environment=DOCVERSION_ENV_FILE=...` line as well.
- Do not add a scheduler service; there is no supported entrypoint.

Reload and start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now docversion
sudo systemctl status docversion --no-pager
```

Follow logs:

```bash
sudo journalctl -u docversion -f
```

If startup fails with a validation error, fix the env file. Production startup refuses a default/short JWT secret, explicitly insecure cookies, and a Cloudinary backend without a URL.

## 9. Configure Nginx

Create `/etc/nginx/sites-available/docversion`:

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name api.example.com;

    client_max_body_size 2m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 360s;
        proxy_send_timeout 360s;
    }
}
```

Enable it and test:

```bash
sudo ln -s /etc/nginx/sites-available/docversion /etc/nginx/sites-enabled/docversion
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx
```

The long proxy timeout matters because `POST /run-now` executes the pipeline inline.

## 10. Enable TLS

```bash
sudo certbot --nginx -d api.example.com
```

Verify automatic renewal:

```bash
sudo systemctl status certbot.timer --no-pager
sudo certbot renew --dry-run
```

After TLS is active, keep HTTPS-only origins in `DOCVERSION_CORS_ORIGINS` and `DOCVERSION_FRONTEND_URL`.

## 11. Public document domains

Public documents are served by `GET /docs/{slug}` only when the request `Host` matches a verified `organizations.custom_domain`. There is no API to set or verify the domain; it is a database operation today.

To serve a customer domain:

1. Add a DNS record pointing the domain to this server.
2. Add the domain to the Nginx `server_name` list, or rely on the default server block to receive it.
3. Set `organizations.custom_domain` and `organizations.custom_domain_verified_at` in the database.
4. Obtain a certificate for the domain, or use a wildcard certificate.

Nginx must pass the original `Host` header (the configuration above does). Do not rewrite it to the API hostname, or public-document resolution will fail.

See [Public documents](user-guide/public-docs.md).

## 12. Verify the installation

From the server:

```bash
curl -fsS http://127.0.0.1:8000/
curl -fsS http://127.0.0.1:8000/openapi.json >/dev/null && echo "openapi ok"
```

Through Nginx:

```bash
curl -fsS https://api.example.com/ 
curl -fsS https://api.example.com/openapi.json >/dev/null && echo "tls ok"
```

Database heartbeat:

```bash
sudo -u docversion env DOCVERSION_ENV_FILE=/etc/docversion/.env \
  bash /opt/docversion/scripts/db_heartbeat.sh
```

`GET /health` returns `503` even on a healthy deployment. Do not use it as a load-balancer health check. Use the heartbeat script or a synthetic authenticated request. See [Known limitations](known-limitations.md).

## 13. Create the first user

Registration is public, but login requires email verification. If SMTP is configured, register through the API and complete the link sent to the frontend. If SMTP is not configured, use the development seeding snippet in [Getting started](getting-started.md#7-create-a-verified-development-user), or insert a verified user through an administrative process you control.

Invitations are not a viable onboarding path yet: the API does not send the invitation email, and there is no set-password endpoint.

## 14. Post-install tasks

- Configure the backup timer: [Backups and restore](operations/backups-and-restore.md).
- Add monitoring for the heartbeat, disk space, certificate expiry, and API latency.
- Review [Security checklist](operations/security-checklist.md).
- Record the installed commit and Alembic revision.
- Keep the service on one worker until the shared-lock issue is fixed.

## Uninstall

Stop and disable the service, remove the unit, then remove the application and data only after taking a backup:

```bash
sudo systemctl disable --now docversion
sudo rm /etc/systemd/system/docversion.service
sudo systemctl daemon-reload
```

The database, `/var/lib/docversion`, and `/etc/docversion` are not removed automatically.
