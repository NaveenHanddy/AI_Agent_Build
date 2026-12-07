# Changelog

Each finished stage is a release, tagged in git as `vN.0.0`. Fixes to a released stage are `vN.0.1`, `vN.0.2` and so on. See "Versions" in CLAUDE.md.

## Unreleased
- Stage 2 (Design) task list: docs/TASKS.md, tasks 13–24.
- Stage 2 design docs: DATA_MODEL, API, ARCHITECTURE and SECURITY (planned sections), and the new DESIGN_AGENTS.md.
- Architecture Design Agent (FR-005): the design workflow's first step produces a draft architecture (stack with reasons, components, integrations, infrastructure, high- and low-level design, Mermaid component and data-flow diagrams, decisions), traced to requirement codes with coverage and diagram checks and one retry; stable CMP/INT/INF/DEC ids; design versions with review, edit, approve and reject (`/api/designs/...`); approval writes architecture decisions to the project context and releases the workflow gate. Prompt `architecture-design-v1`. Migrations `designs.0001_initial`, `requirements.0006_approval_design_version`, `context.0002_contextentry_source_design_version`.
- Orchestrator (FR-016, FR-024): design workflows (`workflow_runs`, `agent_tasks`) with dependencies, owner approval gates, automatic retry of temporary failures, cancel, resume and an execution log; approvals of every kind with `GET /projects/{id}/approvals` (the `approvals.version` column is renamed `requirement_version`, rows kept). Analyses and workflows don't run at the same time. Migrations `workflows.0001_initial`, `requirements.0005_approvals_of_every_kind`.
- Project context (FR-019): a Context tab with standards and technology choices; approved requirements are added automatically; `context.build_for` assembles each agent's input per project; runs record an `input_hash`, and an analysis of unchanged input reuses the earlier result ("Analyse again anyway" forces a fresh run). Migrations `context.0001_initial`, `agents.0005_agentexecution_input_hash`.
- SRS export (FR-004): Word (DOCX) and PDF downloads of a version's SRS from the SRS tab; approved versions export their frozen SRS, drafts are marked DRAFT. New dependency `weasyprint` (needs Pango and HarfBuzz, see SETUP.md).
- File input (AR-09): upload PDF, Word (DOCX), Markdown or text, such as an existing SRS, on the Requirements tab; its text becomes requirement input. Type detected from the bytes, 10 MB limit, files kept for download. New dependencies `pypdf` and `python-docx`; migration `requirements.0004_requirement_files`; nginx allows 11 MB on the upload path only.
- Measurable non-functional requirements (AR-10): metric, target and unit on NFRs; prompt `requirement-analysis-v2` proposes inferred targets with a question; approval is blocked until every NFR has a target; targets in the editor and the SRS. Migration `requirements.0003_item_targets`.
- Model providers beyond OpenAI: Anthropic (Claude), Google Gemini, Groq and any OpenAI-compatible platform, chosen with `seed_model_config --provider`; `run_agent_evals --provider --model` compares them.
- Agent evaluation set (AR-01): 10 made-up cases with deterministic checks; `manage.py run_agent_evals` scores the active prompt and model, saves the run and compares it with the previous one.

## v1.0.0 (2026-12-04): Stage 1, MVP
The first release: requirement text in, a reviewed and approved SRS out. The acceptance check against SRS section 13 is in docs/ACCEPTANCE.md, and installation is in docs/SETUP.md.

- **Accounts:** register, log in, log out; session authentication with CSRF protection.
- **Projects:** create, edit, archive and restore; members with owner, editor and viewer roles; project data isolated per user.
- **Model interface:**
  - provider interface, OpenAI provider and a fake provider for tests
  - configuration from the `ai_model_config` table
  - retries with backoff, timeouts, and token usage recorded for every call
- **Requirement Analysis Agent:**
  - a LangGraph graph with schema-validated output and one retry with errors
  - secrets and personal data masked before any model call
  - token and time limits
- **Analysis runs:**
  - run by Celery and Redis, with status polling, cancel and resume
  - runs whose worker died are marked interrupted
  - an agent registry for future agents
- **Requirements:**
  - submitted text is never changed
  - numbered versions with stable item codes (FR-, NFR-, BR-, TR-)
  - drafts are edited in place; editing an approved version creates a new draft
  - owner approval
  - SRS markdown frozen at approval
- **Usage and audit:** per-run usage totals; an append-only audit log with an owner-only Activity view.
- **Web app:** React screens for login, projects, members, requirement input, analysis status, review and edit, approval, SRS view and download, usage and activity.
- **Tests:**
  - backend: 327 tests (pytest, PostgreSQL)
  - frontend: 40 tests (Vitest)
  - a browser journey (Playwright)
  - no test calls a real model
- **Deployment:** nginx, Gunicorn and Celery under systemd (examples in `deploy/`), with HTTPS proxy settings and logs to stderr.
