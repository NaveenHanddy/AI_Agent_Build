# AI Software Development Platform

Multi-agent platform that turns software requirements into software. **We are building Stage 3 (build and test existing
projects)**, on top of Stage 2 (Design): Docker sandbox, workspaces and Git, stack profiles, baseline and scans,
Repository Analysis, QA, Defect Analysis and Coding Agents, fix loop, reports (docs/TASKS.md, tasks 26–53; SRS 16.5).

## Read before working
- docs/TASKS.md: what to build next. Do one task at a time.
- docs/ARCHITECTURE.md, docs/DATA_MODEL.md, docs/API.md
- docs/REQUIREMENT_AGENT.md: before touching agent code
- docs/DESIGN_AGENTS.md: before touching the architecture or database agents
- docs/SECURITY.md, docs/TESTING.md
- docs/SRS.md: full product scope; section 16 overrides earlier sections, and 16.5 (v1.2, Stage 3) overrides 16.1–16.4. Open only the parts you need.

## Stack
Ubuntu, Python, Django, Django Ninja, PostgreSQL, Celery, Redis, LangGraph, OpenAI API, React + TypeScript, Pytest, Playwright;
Stage 3 adds rootless Docker (CLI) and Git.

## Rules
- Propose a plan and wait for approval before editing.
- Only `ai_models/` may import a provider SDK.
- Agent output is validated against a Pydantic schema before it is saved.
- Every query for project data is filtered by the user's project access.
- Never read, print or commit `.env`. Add new variables to `.env.example`.
- Tests never call a real model; use the fake provider.
- Do not delete or weaken a test to make it pass.
- Do not add features from later stages: `build_new` (new projects), pull request creation, the local runner, stack profiles
  other than Django + React and Java Maven, pgvector embeddings, Ollama.
- Agents never get a free shell, never touch the host, and stack knowledge stays in stack profiles (docs/SECURITY.md, Stage 3).
- Ask before adding a dependency.

## Versions
- Each finished stage is released as an annotated git tag, `vN.0.0` for stage N (Stage 1 is `v1.0.0`), after its acceptance check passes.
- Fixes to a released stage are `vN.0.1`, `vN.0.2` and so on.
- Every release gets a dated entry in CHANGELOG.md. Changes not yet released are listed under "Unreleased".
- Never move or delete a tag that has been pushed.

## Definition of done
Tests pass, migrations are included, docs are updated, and the task is ticked in docs/TASKS.md.

## Commands
Full install, production and troubleshooting: docs/SETUP.md.
Update this list as the project is set up.
- Setup: `python3 -m venv .venv && .venv/bin/pip install -r backend/requirements-dev.txt`
- Activate: `source .venv/bin/activate`
- Migrate: `python backend/manage.py migrate`
- Model config: `python backend/manage.py seed_model_config [--provider gemini --model <name>]` (defaults: `AI_PROVIDER`, `AI_MODEL`; safe to rerun)
- Tests: `pytest` (DB user needs CREATEDB to create the test database)
- Agent evals (real model, spends tokens; after prompt or model changes): `python backend/manage.py run_agent_evals`
- Browser journey: `pytest -m e2e` (once: `playwright install chromium` and the frontend `npm install`; no Redis or server needed)
- Worker (needs Redis running): `cd backend && celery -A config worker -l info`
- Server: `python backend/manage.py runserver` (health check: `GET /api/health`, API docs: `/api/docs`)
- Frontend setup: `cd frontend && npm install` (Node 22.22.2 or later)
- Frontend dev server: `cd frontend && npm run dev`, then open http://localhost:5173 (needs the Django server)
- Frontend tests: `cd frontend && npm test`; build with type check: `npm run build`
