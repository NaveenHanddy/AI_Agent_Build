# Architecture
Stage 1 is built. "Stage 2 (planned)" at the end is the design for tasks 14–23.

React UI -> Django Ninja API -> Celery task (Redis) -> LangGraph requirement graph -> model interface -> OpenAI
                      \-> PostgreSQL

## Folders
- backend/config: settings, API root, error shape
- backend/common: shared abstract models (timestamps)
- backend/accounts: users, login
- backend/projects: projects, members
- backend/requirements: inputs, versions, SRS, approval
- backend/agents: agent_executions table; registry.py (agent name -> runner); requirement_agent/: graph, prompts, schemas, masking, runner
- backend/ai_models: provider interface, OpenAI client, fake client, usage logging
- backend/audit: audit_logs (append-only), `record()`, owner-only read endpoint
- frontend/: React + TypeScript (Vite); see Frontend below
- tests/

## Decisions
- Auth: Django session authentication with CSRF protection.
- Analysis runs asynchronously; the UI polls run status.

## Analysis runs (backend/agents: services.py, tasks.py, api.py)
- Start: the run is saved as `pending` and the Celery task `agents.run_analysis` is queued after the transaction commits. One pending or running run per project.
- The worker takes the run only from `pending` (a duplicate delivery does nothing), then every status write requires it to still be `running`.
- Cancel sets `cancelled` at once. The worker checks before every step, and the save step re-checks under a row lock in the same transaction that creates the version, so a cancelled run never saves a draft. A queued task finds the run cancelled and does nothing.
- Time limit: `AGENT_RUN_TIME_LIMIT_SECONDS` (600) soft limit, which fails the run readably; Celery kills the task 30 s later.
- Crashed worker: tasks are acknowledged on receipt and never redelivered. A run still `running` more than time limit + 90 s after its last update is marked `interrupted` when it is read, resumed or blocks a new run.
- Resume (failed, interrupted, cancelled): back to `pending` and queued again. It continues from the saved state: saved valid output -> validate and save without a model call; saved masked text -> analyze; otherwise check_input. Attempts and the token budget start fresh.
- Agents: each run names its `agent`, and the Celery task runs the runner registered for it in `agents.registry` (an unknown name fails the run readably). A new agent adds a runner; status, cancel, resume, usage and audit work unchanged.
- Deployment: nginx serves `frontend/dist` and proxies `/api` and `/admin` to Gunicorn; a Celery worker runs analyses (docs/SETUP.md, deploy/).
- Broker: Redis (`REDIS_URL`); no result backend, status lives in agent_executions. Tests run tasks eagerly and need no Redis.
- Provider interface: `generate(messages, schema, model, timeout) -> (parsed_output, usage)`.
- Model names come from configuration, never from code: the active `ai_model_config` row for a purpose. `manage.py seed_model_config` creates it from `--provider`/`--model`, or `AI_PROVIDER`/`AI_MODEL` (safe to rerun). Without it, calls fail with a message that says to run the command.

## Model interface (backend/ai_models)
- Agents call only `ai_models.service.generate(purpose, messages, schema, execution | eval_run, timeout=None, config=None)` (`config` lets eval runs compare another model without changing the active one). It looks up the active config, calls the provider, validates the output against the Pydantic schema, and records one `ai_model_usage` row for every call, including failed ones.
- Providers implement `ModelProvider.generate(messages, schema, model, timeout) -> (parsed_output, usage)`. `ai_models.registry` builds one for every entry in `settings.MODEL_PROVIDERS` (task 14b):
  | Name | Platform | Module | How JSON is requested |
  |---|---|---|---|
  | openai | OpenAI | `providers/openai_provider.py` (Responses API) | JSON schema, non-strict |
  | anthropic | Anthropic (Claude) | `providers/anthropic_provider.py` (Anthropic SDK) | `output_config` JSON schema, adapted by `anthropic.transform_schema` |
  | gemini, groq, and any name in `AI_PROVIDERS` | Google Gemini, Groq, other OpenAI-compatible platforms | `providers/openai_compatible.py` (OpenAI SDK, Chat Completions, the platform's base URL) | `json_schema` (non-strict) or `json_object` with the schema in the prompt, per platform (`*_JSON_MODE`) |
- Keys come only from the environment: each platform's key is read when a call is made, and a missing key fails before any request with "Set <NAME> in .env to use provider '<name>'". Base URLs must be https.
- Platforms differ in how faithfully they follow a schema, so every reply is validated against the Pydantic schema in `parse_output`, and the agent's one retry sends the problems back. Anthropic calls set `max_tokens` to `AI_MODEL_MAX_OUTPUT_TOKENS` (16000), and compatible platforms use it as a cap.
- Errors subclass `ModelError` with a `code` and a user-readable `message`. `ModelTimeout`, `ModelRateLimited` and `ModelUnavailable` are `temporary`. `ModelOutputError` (bad JSON, schema mismatch, incomplete or empty reply) carries `errors` to send back to the model on the agent's one allowed retry. `ModelConfigError` (no active config, unknown provider, missing or rejected API key, unknown model), `ModelQuotaExceeded` and `ModelRequestError` are permanent.
- Retries live in `service.generate()`, not in providers, so every provider behaves the same and every attempt gets its own usage row. Temporary errors are retried up to `AI_MODEL_MAX_RETRIES` (default 3) times. The wait doubles from 1 s with jitter, capped at 20 s; a provider's `Retry-After` is used instead when given (same cap). Permanent errors are not retried.
- OpenAI (`providers/openai_provider.py`): Responses API with the Pydantic schema as a JSON-schema output format, `store=False`, per-request timeout, SDK retries off (`max_retries=0`). Key from `OPENAI_API_KEY`; if empty, calls fail before any request. Error mapping:

Error mapping (OpenAI and OpenAI-compatible platforms; Anthropic is the same, plus 529 overloaded as unavailable and 402 or `billing_error` as quota exceeded). Messages name the platform and never include the response body.

| OpenAI | Model error | Retried |
|---|---|---|
| Timeout | ModelTimeout | yes |
| Connection error, 5xx, 408, failed response | ModelUnavailable | yes |
| 429 | ModelRateLimited (with Retry-After) | yes |
| 429 `insufficient_quota` | ModelQuotaExceeded | no |
| 401, 403, 404 | ModelConfigError | no |
| Other 4xx | ModelRequestError | no |

- Error messages are fixed text and never contain the API key or the provider's response body (which can echo user text). Logs record only status, error code and request id.
- Tests use `FakeProvider` (`ai_models/providers/fake.py`), installed for every test by `tests/conftest.py`. The real registry never contains it.
- Default timeout per attempt: `AI_MODEL_TIMEOUT_SECONDS` (60).
- Retries: up to 3 retries (4 attempts) with backoff for temporary errors; then mark the run failed with a readable message. Details under Model interface.
- Ollama is not built in Stage 1; the interface must allow adding it.
- A run saves its state after each step so it can resume. A crashed worker's run is marked interrupted and can be restarted by the user.

## Frontend (frontend/)
- Vite + React 19 + TypeScript + React Router. No CSS or data-fetching framework.
- `src/api/client.ts`: same-origin fetch with the session cookie; fetches the CSRF token before the first write and again after login or register (Django rotates it); sends `X-CSRFToken` on every write; turns `{"error": ...}` into `ApiError`; a 401 outside `/auth/` returns to the login page. `src/api/endpoints.ts` has one typed function per endpoint in docs/API.md.
- Pages: `/login` (log in, register), `/projects` (list, create), `/projects/:id` (tabs: Requirements = text, analysis status with 2 s polling, cancel, resume, clarification answers; Versions; Members; Usage; Settings), `/versions/:id` (review, edit, approve, SRS).
- Stage 2 screens (task 23): the project's **Design** tab (`DesignPanel`: start the design workflow from the latest approved requirements, or "Update designs" when an approved design is out of date; the latest run's steps and gates with 2 s polling while it is active, cancel and resume, links to the design a gate waits on; architecture and database versions; approval history) and `/designs/:id` (`DesignPage`: the design rendered section by section with out-of-date badges and reasons, edit as JSON with the backend's checks, approve or reject for owners, the SQL script download for database designs).
- Diagrams (`MermaidDiagram`): `mermaid` is loaded on first use (a separate chunk), initialised once with `securityLevel: "strict"` and HTML labels off; the SVG it returns is shown as an `<img>` data URI, so it can't run scripts or load anything. If a diagram can't be drawn, its source is shown instead.
- Buttons follow the user's role, but the API enforces every rule.
- Model output is shown as React text (escaped). The SRS is rendered with react-markdown with raw HTML skipped and unsafe URLs removed. `dangerouslySetInnerHTML` is not used.
- Development: Vite (port 5173) proxies `/api` to Django (port 8000), so cookies and CSRF work as same-origin. Serving the built `dist/` in production is described in the setup guide (task 12).
- Tests: Vitest + Testing Library with a fake fetch (`src/test/fakeApi.ts`); no backend needed.

## Stage 2 (planned)
```
React UI -> API -> workflows (orchestrator) -> Celery -> agent registry -> requirement / architecture / database agents -> model interface
                                     \-> PostgreSQL (workflow state, design versions, approvals, context, files)
```
- **New backend apps:**
  - `workflows`: runs, tasks, the orchestrator, approval gates (built, task 19)
  - `designs`: design versions, editing, approval, the SQL generator, staleness (built in tasks 20–22)
  - `context`: project context (built, task 18)
- **New agent packages:** `agents/architecture_agent`, `agents/database_agent`, and `agents/evals` (eval cases and scoring).
- **File input (built):** `requirements/files.py` (type detection and extraction), `services.upload_requirement_file`, the `requirement_files` table, and `config.middleware.UploadSizeMiddleware`. Extraction runs in the upload request, not in Celery: files are at most 10 MB and 500 pages.
- **SRS export (built):** `requirements/export.py`, served by `GET /versions/{id}/export`. Built in the request (no Celery): an SRS is small.

### Orchestrator (task 19, built)
- App `backend/workflows`: `templates.py` (task lists), `services.py` (start, `advance`, gates, cancel, resume), `tasks.py` (`workflows.advance`), `api.py`. `agents.tasks.run_analysis` and `agents.services.cancel_analysis` call `workflows.services.on_execution_finished`, which queues `advance` for the step's workflow.
- A step's execution `input` is the run's input plus `workflow_run_id`, `task_key`, `upstream` (outputs of succeeded steps, such as the approved architecture's `design_version_id`) and `fresh`. A runner reports success with `design_version_id` (or `version_id`) in its state, and marks a temporary failure with `error_temporary: true`.
- Gates are decided with `decide_gate(gate, approved, user)`, which the code approving the gate's subject calls in its own transaction (`waiting_gate_for` finds the gate waiting on a design version).
- A workflow template is a list of tasks with dependencies, defined in code. Template `design`:
  1. `architecture` (agent)
  2. `architecture_approval` (gate)
  3. `database` (agent, after the gate)
  4. `database_approval` (gate)
- The state lives in `workflow_runs` and `agent_tasks`. The Celery task `workflows.advance(run_id)` is the only thing that moves a workflow on. It runs after commit whenever a run starts, an agent task's execution finishes, or an approval or rejection is saved.
  - It locks the workflow run, then starts every task whose dependencies have succeeded.
  - Agent tasks create an `agent_executions` row (with the task's `agent`) and queue the existing `agents.run_analysis` task, which uses the registry.
  - When an agent task succeeds, its gate becomes `waiting_approval`, and so does the workflow.
- **Approving the gate's design version** marks the gate succeeded and calls `advance`. Rejecting it cancels the workflow.
- **Retries:** a failed agent task is retried automatically up to `max_attempts` (2) when its error is temporary (timeout, rate limit, provider unavailable), each time with a new execution. Otherwise (and for a step whose worker died) the workflow fails with that task's readable error.
- **Rejection** cancels the workflow and marks the rejected step; resuming runs that step again with `fresh: true`, so a new draft is made.
- **Resume** re-queues failed, cancelled and interrupted tasks; tasks that succeeded aren't run again. **Cancel** cancels the running execution and the workflow.
- **Execution log:** the workflow's tasks and their executions (steps, errors, usage), plus audit entries (`workflow.*`, `design.*`).
- **Decision:** our own orchestrator, with its state in PostgreSQL, rather than one LangGraph graph per workflow. It's easy to inspect, resume and audit, and each agent keeps its own small graph.

### Design versions (tasks 20 and 21)
- Built for task 20: app `backend/designs` (`models.py`, `checks.py` code checks, `ids.py` stable section ids, `services.py` create, edit, approve, reject, `api.py`), `agents/design_agent` (the shared LangGraph runner and prompt helpers: check_input -> reuse_check -> generate -> validate -> save, one retry with the problems) and `agents/architecture_agent` (schema, prompt, spec). The registry runs `architecture_design` with it.
- Built for task 21: `agents/database_agent` (schema, prompt, spec; it gets the approved architecture in an `<architecture>` block via `context.build_for`), `designs/database_checks.py` (the consistency review) and `designs/sql.py` (the DDL generator, `GET /designs/{id}/sql`).
- A design agent uses the active model for its purpose (`architecture_design`, `database_design`) and, without one, the `requirement_analysis` model, so one `seed_model_config` is enough; `seed_model_config --purpose architecture_design` sets a separate one.
- A design agent fails a run with `error_temporary: true` in its state when the model error is temporary, so the orchestrator retries it.
- They follow the requirement-version lifecycle, in one `design_versions` table with a `kind`. The content is checked against the kind's Pydantic schema and code checks (docs/DESIGN_AGENTS.md) before every save, whether by an agent or an edit.
- The SQL script is generated by code from the validated tables and never run.
- Diagrams are stored as Mermaid text and drawn in the browser (task 23, built).

### Project context and input hashes (task 18, built)
- App `backend/context`: `project_context` entries, `context.services` (entries, the automatic requirements entry written inside `approve_version`, `build_for`, `input_hash`, `find_reusable`) and the API. Project page tab "Context".
- `context.services.build_for(agent, project, sources)` assembles what an agent needs: the approved versions, active context entries, and for change requests the earlier design. It's always filtered by project.
- The run's `input_hash` is the sha256 of that input plus the prompt version and model. If a succeeded run of the same agent in the same project has the same hash, its result is reused instead of calling the model, unless the user asks for a fresh run. The requirement analysis does this in its `reuse_check` step; the design agents will in tasks 20 and 21.

### Change requests (task 22, built)
- `designs/stale.py`. When a requirement version is approved (inside `approve_version`), the latest **approved** design of each kind made from an earlier requirement version gets `stale_sections`, recomputed against that design's own requirement version (so several approvals in a row add up):
  - every section whose `requirement_codes` include a code that was changed (any field) or removed between the two versions
  - a whole-document note (`scope: additions`) for new codes
- A database design also goes stale (`scope: all`) when its architecture does, and when a different architecture is approved after it (not when the same content is carried over).
- Marking never changes a design's content. A draft made from an older requirement version, or an approved design with stale sections, can't be approved until it is updated.
- The `design_update` workflow has the same steps as `design`; its input has `update: true`. Each design agent then gets the latest approved design of its kind (`<design>`), the stale sections and the code changes (`<changes>`), and the update rules (prompt `<agent prompt>+design-update-v1`). A code check (`stale.unchanged_errors`) rejects output in which a section that isn't stale is missing or different, and it goes back to the agent once like any invalid output. The result is a new draft based on the approved design.
- No model call when there is nothing to redo: if no section is stale, the step saves a new draft with the same content for the new requirement version; if the approved design is already made from that version and has no stale sections, the step keeps it and its gate passes at once.

### Files and exports (tasks 16 and 17)
- **Storage:** uploads go to `DJANGO_MEDIA_ROOT` (default `<repo>/media/`, ignored by git). It's outside the web root, nginx doesn't serve it, and files are downloaded only through the API after a project access check.
- **Extraction:** text is extracted with `pypdf` (PDF) and `python-docx` (DOCX), or decoded as UTF-8 (Markdown, text). The type is detected from the file's bytes. Nothing in a file is executed, and its text is untrusted data.
- **Exports:** the SRS markdown (frozen for approved versions, rendered now for drafts) is read by a small parser for the subset `requirements/srs.py` writes: headings, bullets, numbered items, paragraphs, bold and italic. Everything else stays literal text. DOCX is built from it with `python-docx`. PDF is built with WeasyPrint from HTML in which every text run is escaped again, with inline CSS, no base URL and a URL fetcher that refuses every URL.
