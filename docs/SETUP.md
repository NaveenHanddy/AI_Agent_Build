# Setup guide (Stages 1 and 2)

Tested on Ubuntu 24.04 with Python 3.12, PostgreSQL 16, Redis 7 and Node 22. The nginx example was checked with Ubuntu's nginx 1.24.

The guide has two paths:
- **Local:** one person on their own machine; sections 1 to 6.
- **Team server:** HTTPS behind nginx; section 7, after sections 1 to 5.

## 1. Install the prerequisites
```bash
sudo apt update
sudo apt install -y git python3 python3-venv python3-dev postgresql redis-server
# For PDF export (WeasyPrint): Pango and HarfBuzz
sudo apt install -y libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0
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
| AI_PROVIDER, AI_MODEL | e.g. `gemini` and a Gemini model name | The model `seed_model_config` sets up (step 4). For `openai`, `OPENAI_MODEL` also works. |
| OPENAI_API_KEY, ANTHROPIC_API_KEY, GEMINI_API_KEY, GROQ_API_KEY | the key for each platform you use | Only the active provider's key is needed. Leave them all empty to try everything except real analyses. See "Choosing a model provider" below. |
| AI_PROVIDERS and AI_PROVIDER_<NAME>_… | empty | Other OpenAI-compatible platforms (see below). |
| AI_MODEL_MAX_OUTPUT_TOKENS | 16000 | Longest reply per model call. |
| AI_MODEL_TIMEOUT_SECONDS, AI_MODEL_MAX_RETRIES | 60, 3 | Per model call. |
| REQUIREMENT_MAX_CHARS | 50000 | Longest requirement text accepted, typed or extracted from a file. |
| DJANGO_MEDIA_ROOT | `<repo>/media` | Where uploaded requirement files are kept (server: `/srv/ai-platform/media`). Never served by nginx. |
| REQUIREMENT_FILE_MAX_BYTES, REQUIREMENT_FILE_MAX_PAGES | 10485760, 500 | Largest upload and most PDF pages. If you raise the size, raise `client_max_body_size` for the upload location in the nginx config too. |
| AGENT_MAX_TOKENS_PER_RUN, AGENT_RUN_TIME_LIMIT_SECONDS | 100000, 600 | A run that goes over is stopped with a readable error. |
| DJANGO_LOG_LEVEL | `WARNING` | Logs go to the terminal, or to the systemd journal on a server. |
| DJANGO_CSRF_TRUSTED_ORIGINS, DJANGO_BEHIND_HTTPS_PROXY, DJANGO_SECURE_SSL_REDIRECT, DJANGO_SECURE_HSTS_SECONDS, DJANGO_STATIC_ROOT | leave empty, `false` or `0` | Server only: see section 7. |

### Choosing a model provider
| Platform | Provider name | Key variable | Notes |
|---|---|---|---|
| OpenAI | `openai` | `OPENAI_API_KEY` | |
| Anthropic (Claude) | `anthropic` | `ANTHROPIC_API_KEY` | Uses Claude's structured outputs. |
| Google Gemini | `gemini` | `GEMINI_API_KEY` | Through Gemini's OpenAI-compatible endpoint. |
| Groq | `groq` | `GROQ_API_KEY` | Defaults to `GROQ_JSON_MODE=json_object`, because not every Groq model accepts a JSON schema. |
| Any OpenAI-compatible platform (Mistral, OpenRouter, DeepSeek, Together, xAI, …) | a name you choose | `AI_PROVIDER_<NAME>_API_KEY` | Add `AI_PROVIDERS=<name>` and `AI_PROVIDER_<NAME>_BASE_URL=https://…` (see `.env.example`). |

Then pick the model, using a model name from that platform's documentation:
```bash
python backend/manage.py seed_model_config --provider gemini --model <model name>
```
- **JSON mode:** if a model rejects JSON schemas (the run fails with "rejected the request"), set its `*_JSON_MODE=json_object`.
- **Comparing platforms:** run the evaluation set on another one without changing the active model: `python backend/manage.py run_agent_evals --provider anthropic --model <model name>` (docs/TESTING.md).
- **Where your data goes:** the masked requirement text is sent to the platform you choose, under that platform's terms. Local models (Ollama) arrive in Stage 5, so base URLs must be https for now.

**Before sending real requirements to any model platform:**
- Keys, passwords, tokens, emails, phone numbers and card numbers are masked before any model call.
- Masking is pattern-based, so it can miss things (docs/REQUIREMENT_AGENT.md).
- Until you have checked it against your own data, use made-up text.

## 4. Install and prepare the database
```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt   # a server only needs backend/requirements.txt
source .venv/bin/activate
python backend/manage.py migrate
python backend/manage.py seed_model_config      # from AI_PROVIDER and AI_MODEL, or --provider/--model; safe to rerun
python backend/manage.py createsuperuser        # for /admin (model config, audit log)
cd frontend && npm ci && cd ..
```
To change the model later, edit the active **AI model config** row in `/admin`, or rerun `seed_model_config --provider <name> --model <model>`. The design agents use the same model unless you give them their own: `seed_model_config --purpose architecture_design` (or `database_design`) `--provider <name> --model <model>`.

## 5. Run it locally
Use three terminals, each run from the repository folder with `source .venv/bin/activate`.

| Terminal | Command | What it is |
|---|---|---|
| 1 | `python backend/manage.py runserver` | API on port 8000. Health check: http://127.0.0.1:8000/api/health. API docs: http://127.0.0.1:8000/api/docs |
| 2 | `cd backend && celery -A config worker -l info` | Runs analyses and the design workflow. Without it, runs stay "Waiting for a worker…" and workflow steps stay *pending*. |
| 3 | `cd frontend && npm run dev` | The app: open http://localhost:5173 |

**First run:**
1. Register.
2. Create a project.
3. On **Requirements**, paste made-up text, then **Save text** and **Analyse latest text**.
4. Open the draft when it finishes, then edit and approve it.
5. Read the **SRS document** tab, and download it as Markdown, DOCX or PDF.

**Design (Stage 2):**
1. On **Requirements** you can also upload a PDF, DOCX, Markdown or text file (such as an existing SRS) instead of pasting text; it is analysed the same way.
2. With an approved requirements version, open the **Design** tab and **Start design**. The architecture agent runs first; the workflow then waits for the owner.
3. Follow **Review and decide** to the architecture: read it, look at the diagrams, edit it (as JSON) if needed, then **Approve** (or **Reject**, which stops the workflow; **Resume** tries again).
4. The database agent then runs from the approved architecture. Review and approve it the same way, and **Download SQL script** (the platform never runs it).
5. When a later requirements version is approved, the affected sections of the approved designs are marked *out of date*; **Update designs** on the Design tab redoes only those sections as new drafts.

The owner can see every step on the project's **Activity** tab.

## 6. Run the tests
```bash
pytest                       # backend; skips the browser test
cd frontend && npm test      # frontend
pytest -m e2e                # both journeys (requirements; upload to design and SQL) in a browser; once first: playwright install chromium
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
   DJANGO_MEDIA_ROOT=/srv/ai-platform/media
   ```
   - Create the media folder for the service user only: `install -d -m 700 -o <service user> /srv/ai-platform/media`.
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
- **Backups:** `pg_dump -Fc ai_platform > ai_platform-$(date +%F).dump`. Restore with `pg_restore -d ai_platform`. The database holds everything except uploaded files, including runs, usage and the audit log, so back it up daily and keep `.env` somewhere safe. Back up `DJANGO_MEDIA_ROOT` with it (for example `tar czf media-$(date +%F).tgz -C /srv/ai-platform media`); the requirement text extracted from each file is in the database either way.
- **Rotating a model key:** change the provider's key (such as `GEMINI_API_KEY`) in `.env`, then restart both services.
- **Stuck runs:** if a worker dies, its run is marked *interrupted* about 11 minutes after its last update, and an editor can **Resume** it. A run that stays *pending* means no worker is running or Redis is down. A design workflow whose step was interrupted fails, and **Resume** on the Design tab continues it from that step.
- **Prompt or model changes:** rerun the evaluation set of the agent you changed (`python backend/manage.py run_agent_evals --agent requirement_analysis`, `architecture_design` or `database_design`; spends tokens). See docs/TESTING.md.
- **Usage:** each project's **Usage** tab shows tokens per run. Costs aren't calculated in Stage 1.

## 9. Troubleshooting
| Symptom | Cause and fix |
|---|---|
| Run fails: "No active model is configured for …" | Run `python backend/manage.py seed_model_config` (needs `AI_MODEL`, or `--provider` and `--model`). |
| Run fails: "Set … in .env to use provider …" | Add that platform's key to `.env` and restart. |
| Run fails mentioning the API key or quota | Check the provider's key and your billing on that platform. Then **Resume** the run. |
| Run fails: "rejected the request (HTTP 400)" on Gemini, Groq or another compatible platform | The model may not accept JSON schemas: set its `*_JSON_MODE=json_object`. |
| Runs stay "Waiting for a worker…" | Start the Celery worker. Check `redis-cli ping`. |
| A design step fails: "No active model is configured for …" | The design agents use their own config (`architecture_design`, `database_design`) or else the `requirement_analysis` one: run `seed_model_config`, then **Resume** the workflow. |
| Diagrams show "could not be drawn" | The Mermaid text is shown instead. Fix it with **Edit** (the backend checks it on save). |
| `pytest -m e2e` errors with "Executable doesn't exist" | Run `playwright install chromium` once. |
| PDF export warns about HarfBuzz-Subset | Install `libharfbuzz-subset0` (section 1). |
| `403` "CSRF verification failed" on a server | `DJANGO_CSRF_TRUSTED_ORIGINS` must be exactly the site's origin, such as `https://ai.example.com`. |
| Endless redirects on a server | nginx must send `X-Forwarded-Proto`, and `DJANGO_BEHIND_HTTPS_PROXY=true` must be set. |
| `DJANGO_SECRET_KEY must not be empty` | Fill it in `.env` (section 3). |
| pytest: "permission denied to create database" | Run `ALTER USER ai_platform CREATEDB;` as `postgres`. |
| pytest fails at startup with an anyio or DeprecationWarning error | You're using a different Python environment. Run `source .venv/bin/activate`. |
| The frontend shows "Could not reach the server" | Start `runserver` (local), or check `ai-platform-web` (server). |
| The frontend shows "The API server didn't answer as expected (HTTP 404)" or another code | Another program is answering on the API's port. Check with `ss -ltnp \| grep 8000` and `docker ps`. Then stop that program, or run the API on a free port: `python backend/manage.py runserver 8010` and `cd frontend && API_TARGET=http://127.0.0.1:8010 npm run dev`. |

## Adding a model provider or an agent later
- **Providers:** OpenAI-compatible platforms need only `.env` settings (above). A platform with its own API implements `ai_models.providers.base.ModelProvider`, gets a `kind` in `settings.MODEL_PROVIDERS` and is built in `ai_models.registry.default_providers()`. A future Ollama provider plugs in the same way (Stage 5).
- **Agents:** each one registers a runner in `agents.registry.RUNNERS` and creates its runs with that `agent` name.
