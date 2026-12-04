# Setup guide (Stage 1)

Tested on Ubuntu 24.04 with Python 3.12, PostgreSQL 16, Redis 7 and Node 22. The nginx example was checked with Ubuntu's nginx 1.24.

The guide has two paths:
- **Local:** one person on their own machine; sections 1 to 6.
- **Team server:** HTTPS behind nginx; section 7, after sections 1 to 5.

## 1. Install the prerequisites
```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-dev postgresql redis-server
sudo systemctl enable --now postgresql redis-server
```
**Node.js 22.22.2 or later** (for the frontend). Ubuntu's own package is too old, so use nvm:
```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash   # then open a new terminal
nvm install 22
node --version    # v22.22.2 or later
```
**Check:** `redis-cli ping` prints `PONG`, and `psql --version` prints 16 or later.

## 2. Create the database
Choose your own password. `CREATEDB` lets the tests create their own test database.
```bash
sudo -u postgres psql -c "CREATE USER ai_platform WITH PASSWORD 'choose-a-password' CREATEDB;"
sudo -u postgres psql -c "CREATE DATABASE ai_platform OWNER ai_platform;"
```

## 3. Configure
```bash
git clone <your repository URL> ai-platform && cd ai-platform
cp .env.example .env
chmod 600 .env
```
Edit `.env`. It holds secrets: never commit it, paste it anywhere or share it.

| Variable | Local value | Notes |
|---|---|---|
| DJANGO_SECRET_KEY | output of `python3 -c "import secrets; print(secrets.token_urlsafe(50))"` | Required. Use a different one on each server. |
| DJANGO_DEBUG | `true` locally, `false` on a server | Debug pages show internals: never on a server. |
| DJANGO_ALLOWED_HOSTS | `localhost,127.0.0.1` | Server: its domain name. |
| DATABASE_URL | `postgres://ai_platform:choose-a-password@localhost:5432/ai_platform` | Percent-encode special characters in the password (`@` becomes `%40`). |
| REDIS_URL | `redis://localhost:6379/0` | |
| OPENAI_API_KEY | your key | Leave it empty to try everything except real analyses. |
| OPENAI_MODEL | a model your key can use | Read only by `seed_model_config` (step 4). |
| AI_MODEL_TIMEOUT_SECONDS, AI_MODEL_MAX_RETRIES | 60, 3 | Per model call. |
| REQUIREMENT_MAX_CHARS | 50000 | Longest requirement text accepted. |
| AGENT_MAX_TOKENS_PER_RUN, AGENT_RUN_TIME_LIMIT_SECONDS | 100000, 600 | A run that goes over is stopped with a readable error. |
| DJANGO_LOG_LEVEL | `WARNING` | Logs go to the terminal, or to the systemd journal on a server. |
| DJANGO_CSRF_TRUSTED_ORIGINS, DJANGO_BEHIND_HTTPS_PROXY, DJANGO_SECURE_SSL_REDIRECT, DJANGO_SECURE_HSTS_SECONDS, DJANGO_STATIC_ROOT | leave empty, `false` or `0` | Server only: see section 7. |

**Before sending real requirements to OpenAI:**
- Keys, passwords, tokens, emails, phone numbers and card numbers are masked before any model call.
- Masking is pattern-based, so it can miss things (docs/REQUIREMENT_AGENT.md).
- Until you have checked it against your own data, use made-up text.

## 4. Install and prepare the database
```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt   # a server only needs backend/requirements.txt
source .venv/bin/activate
python backend/manage.py migrate
python backend/manage.py seed_model_config      # model settings from OPENAI_MODEL; safe to rerun
python backend/manage.py createsuperuser        # for /admin (model config, audit log)
cd frontend && npm ci && cd ..
```
To change the model later, edit the active **AI model config** row in `/admin`, or change `OPENAI_MODEL` and rerun `seed_model_config`.

## 5. Run it locally
Use three terminals, each run from the repository folder with `source .venv/bin/activate`.

| Terminal | Command | What it is |
|---|---|---|
| 1 | `python backend/manage.py runserver` | API on port 8000. Health check: http://127.0.0.1:8000/api/health. API docs: http://127.0.0.1:8000/api/docs |
| 2 | `cd backend && celery -A config worker -l info` | Runs analyses. Without it, runs stay "Waiting for a worker…". |
| 3 | `cd frontend && npm run dev` | The app: open http://localhost:5173 |

**First run:**
1. Register.
2. Create a project.
3. On **Requirements**, paste made-up text, then **Save text** and **Analyse latest text**.
4. Open the draft when it finishes, then edit and approve it.
5. Read the **SRS document** tab.

The owner can see every step on the project's **Activity** tab.

## 6. Run the tests
```bash
pytest                       # backend; skips the browser test
cd frontend && npm test      # frontend
pytest -m e2e                # whole journey in a browser; once first: playwright install chromium
```
No test calls a real model, and none needs Redis or a running server.

## 7. Running it for a team (one Ubuntu server, HTTPS)
nginx serves the built app and passes `/api` and `/admin` to Gunicorn. A Celery worker runs analyses. Example files are in `deploy/`.

1. **Service user and code.** Create a user that can't log in, and put the code in `/srv/ai-platform`:
   ```bash
   sudo adduser --system --group --home /srv/ai-platform aiplatform
   sudo -u aiplatform git clone <your repository URL> /srv/ai-platform
   ```
   Then follow sections 1 to 4 as `aiplatform` in `/srv/ai-platform`. Install only `backend/requirements.txt`, and skip `createsuperuser` until the end.
2. **Production `.env`** (mode 600, owned by `aiplatform`):
   ```
   DJANGO_DEBUG=false
   DJANGO_ALLOWED_HOSTS=ai.example.com
   DJANGO_CSRF_TRUSTED_ORIGINS=https://ai.example.com
   DJANGO_BEHIND_HTTPS_PROXY=true
   DJANGO_SECURE_SSL_REDIRECT=true
   DJANGO_SECURE_HSTS_SECONDS=3600
   DJANGO_STATIC_ROOT=/srv/ai-platform/staticfiles
   ```
   - Raise HSTS to 31536000 once HTTPS has worked for a while.
   - Set `DJANGO_BEHIND_HTTPS_PROXY=true` only behind nginx as configured here: it makes Django trust nginx's `X-Forwarded-Proto` header.
3. **Build and check:**
   ```bash
   cd /srv/ai-platform && source .venv/bin/activate
   python backend/manage.py migrate
   python backend/manage.py collectstatic --noinput
   python backend/manage.py check --deploy       # expect only W005 and W021 (see below)
   cd frontend && npm ci && npm run build        # creates frontend/dist
   ```
   `check --deploy` still warns about `SECURE_HSTS_INCLUDE_SUBDOMAINS` (W005) and `SECURE_HSTS_PRELOAD` (W021). Both commit every subdomain of your domain to HTTPS, so they are left off. Turn them on in settings only if that is what you want.
4. **Services:**
   ```bash
   sudo cp deploy/ai-platform-web.service deploy/ai-platform-worker.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now ai-platform-web ai-platform-worker
   ```
5. **nginx and HTTPS:**
   ```bash
   sudo apt install -y nginx certbot python3-certbot-nginx
   ```
   - Get a certificate with `sudo certbot certonly --nginx -d ai.example.com`.
   - Copy `deploy/nginx-ai-platform.conf` to `/etc/nginx/sites-available/`, replace the domain, and link it into `sites-enabled`.
   - Run `sudo nginx -t && sudo systemctl reload nginx`.
6. **Admin user:**
   ```bash
   sudo -u aiplatform /srv/ai-platform/.venv/bin/python /srv/ai-platform/backend/manage.py createsuperuser
   ```
   Then open https://ai.example.com.

**Updating:**
```bash
git pull
pip install -r backend/requirements.txt
python backend/manage.py migrate
python backend/manage.py collectstatic --noinput
cd frontend && npm ci && npm run build && cd ..
sudo systemctl restart ai-platform-web ai-platform-worker
```
Restarting the worker waits for a running analysis to finish, up to its time limit.

## 8. Operations
- **Logs:** `journalctl -u ai-platform-web -u ai-platform-worker`. Log lines never include requirement text, model output or keys. However, a traceback from an unexpected crash can show data from the code that failed, so keep the journal as private as the database.
- **Backups:** `pg_dump -Fc ai_platform > ai_platform-$(date +%F).dump`. Restore with `pg_restore -d ai_platform`. The database holds everything, including runs, usage and the audit log, so back it up daily and keep `.env` somewhere safe.
- **Rotating the OpenAI key:** change `OPENAI_API_KEY` in `.env`, then restart both services.
- **Stuck runs:** if a worker dies, its run is marked *interrupted* about 11 minutes after its last update, and an editor can **Resume** it. A run that stays *pending* means no worker is running or Redis is down.
- **Usage:** each project's **Usage** tab shows tokens per run. Costs aren't calculated in Stage 1.

## 9. Troubleshooting
| Symptom | Cause and fix |
|---|---|
| Run fails: "No active model is configured for …" | Run `python backend/manage.py seed_model_config` (needs `OPENAI_MODEL`). |
| Run fails mentioning the API key or quota | Check `OPENAI_API_KEY` and your OpenAI billing. Then **Resume** the run. |
| Runs stay "Waiting for a worker…" | Start the Celery worker. Check `redis-cli ping`. |
| `403` "CSRF verification failed" on a server | `DJANGO_CSRF_TRUSTED_ORIGINS` must be exactly the site's origin, such as `https://ai.example.com`. |
| Endless redirects on a server | nginx must send `X-Forwarded-Proto`, and `DJANGO_BEHIND_HTTPS_PROXY=true` must be set. |
| `DJANGO_SECRET_KEY must not be empty` | Fill it in `.env` (section 3). |
| pytest: "permission denied to create database" | Run `ALTER USER ai_platform CREATEDB;` as `postgres`. |
| pytest fails at startup with an anyio or DeprecationWarning error | You're using a different Python environment. Run `source .venv/bin/activate`. |
| The frontend shows "Could not reach the server" | Start `runserver` (local), or check `ai-platform-web` (server). |

## Adding a model provider or an agent later
- **Providers:** they implement `ai_models.providers.base.ModelProvider` and are added in `ai_models.registry.default_providers()`. An `ai_model_config` row then selects them by name. A future Ollama provider plugs in the same way (Stage 5).
- **Agents:** each one registers a runner in `agents.registry.RUNNERS` and creates its runs with that `agent` name.
