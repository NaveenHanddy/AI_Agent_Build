# Changelog

Each finished stage is a release, tagged in git as `vN.0.0`. Fixes to a released stage are `vN.0.1`, `vN.0.2` and so on. See "Versions" in CLAUDE.md.

## Unreleased
- Generic approvals and gates (task 27): approval subjects are registered in `workflows/subjects.py`, and a gate finds the subject it waits on through that registry (`agent_tasks.subject`) instead of a design-specific lookup; the change-set, push and fix-limit subjects register with their tables in tasks 32, 44 and 45. Each workflow template has its own start check and allowed project modes. Projects get `mode` (`test_existing`, editors) and the major-change thresholds `major_change_files` (10) and `major_change_lines` (300, owner only). `GET /projects/{id}/approvals` adds `subject_type`. Migrations `projects.0002_project_mode_and_change_thresholds`, `workflows.0002_agent_task_subject` (fills the subject of existing gates). Design workflows behave as before, except that a gate whose step produced nothing to approve now fails the run with a readable error instead of waiting for ever.
- Stage 3 plan (task 26): SRS v1.2 amendment (section 16.5: existing projects, stack profiles, sandbox, Git rules, code privacy, fix loop, AR-15 to AR-27), the Stage 3 task list (tasks 26–53) and planned Stage 3 sections in ARCHITECTURE, DATA_MODEL, SECURITY and API. `build_new` moves to a later stage.
- SECURITY.md: corrected the Semgrep licence note (engine LGPL 2.1; Semgrep Registry rules for internal business use only; third-party rules have their own licences; our own rules unrestricted).

## v2.0.0 (2026-12-07): Stage 2, Design
Approved requirements in, reviewed and approved architecture and database designs out, run by an orchestrator with approval gates. The acceptance check against the Stage 2 parts of the SRS is in docs/ACCEPTANCE.md, and installation is in docs/SETUP.md.

- **Tests:** backend 623 tests (pytest, PostgreSQL), frontend 73 tests (Vitest), two browser journeys (Playwright); no test calls a real model.
- **Owner checklist:** done on 2026-12-07 with a real model (docs/ACCEPTANCE.md).
- **Known gap:** change-request runs (`design-update-v1`) are not evaluated yet (AR-01, docs/ACCEPTANCE.md).

- Form errors: every form keeps the error's space, so a message no longer moves the fields or buttons. Editing a field, switching between Log in and Register, or closing an editor clears the last error. A reply from a program that isn't the API (for example another app holding port 8000) gives "The API server didn't answer as expected" with a pointer to SETUP.md, instead of "The request failed (HTTP 404)". The rules are in docs/TESTING.md.
- Design-agent evaluation cases (AR-01, task 25): `run_agent_evals --agent architecture_design` and `--agent database_design` score the design prompts and model on 5 made-up cases each (database cases carry a fixed, valid architecture). Output counts as valid only after the agents' own schema and code checks, with one retry. New check types: components, integrations, stack choices, tables, entities, foreign keys, unique columns, named columns and requirement tracing. Check types are now registered per agent in each agent's `eval_set.py`; requirement-agent scoring is unchanged. Each run saves the model actually used (the design agents fall back to the requirement analysis model, like real runs). `database_checks` takes the architecture's content instead of a row (no behaviour change). Change-request runs (`design-update-v1`) are not evaluated yet.
- Stage 2 (Design) task list: docs/TASKS.md, tasks 13–24.
- Stage 2 design docs: DATA_MODEL, API, ARCHITECTURE and SECURITY (planned sections), and the new DESIGN_AGENTS.md.
- Stage 2 acceptance check (docs/ACCEPTANCE.md) and a second browser journey (upload, requirements, design workflow, approvals, SRS and SQL downloads); SETUP.md covers Stage 2; activity log labels for design and workflow events.
- Design screens: a Design tab with workflow progress, approval gates, cancel/resume, design versions, out-of-date markers and approval history; a design page with section-by-section review, diagrams (Mermaid, strict security level, shown as images), JSON editing, approve/reject and the SQL download. New frontend dependency: `mermaid` 12.4.1.
- Change requests (AR-04): approving a new requirement version marks only the affected sections of the approved designs stale (and a database design whose architecture changed); the `design_update` workflow sends the approved design, the stale sections and the code changes to the agents, rejects changes to sections that aren't stale, and saves new drafts (no model call when nothing needs redoing). Approved designs are never overwritten.
- Database Design Agent (FR-006): the design workflow's second step produces a draft database design (entities, tables, columns, keys, indexes, checks, relationships, Mermaid ER diagram) from the approved architecture; a code-based consistency review is fed back to the agent once; stable ENT/TBL ids; the PostgreSQL DDL script is generated by code from the validated tables and offered at `GET /designs/{id}/sql` (never run). Prompt `database-design-v1`.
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
