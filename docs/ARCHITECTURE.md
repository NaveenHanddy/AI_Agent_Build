# Stage 1 architecture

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
- Model names come from configuration, never from code: the active `ai_model_config` row for a purpose. `manage.py seed_model_config` creates it from `OPENAI_MODEL` (safe to rerun). Without it, calls fail with a message that says to run the command.

## Model interface (backend/ai_models)
- Agents call only `ai_models.service.generate(purpose, messages, schema, execution, timeout=None)`. It looks up the active config, calls the provider, validates the output against the Pydantic schema, and records one `ai_model_usage` row for every call, including failed ones.
- Providers implement `ModelProvider.generate(messages, schema, model, timeout) -> (parsed_output, usage)` and are listed in `ai_models.registry.PROVIDERS`.
- Errors subclass `ModelError` with a `code` and a user-readable `message`. `ModelTimeout`, `ModelRateLimited` and `ModelUnavailable` are `temporary`. `ModelOutputError` (bad JSON, schema mismatch, incomplete or empty reply) carries `errors` to send back to the model on the agent's one allowed retry. `ModelConfigError` (no active config, unknown provider, missing or rejected API key, unknown model), `ModelQuotaExceeded` and `ModelRequestError` are permanent.
- Retries live in `service.generate()`, not in providers, so every provider behaves the same and every attempt gets its own usage row. Temporary errors are retried up to `AI_MODEL_MAX_RETRIES` (default 3) times. The wait doubles from 1 s with jitter, capped at 20 s; a provider's `Retry-After` is used instead when given (same cap). Permanent errors are not retried.
- OpenAI (`providers/openai_provider.py`): Responses API with the Pydantic schema as a JSON-schema output format, `store=False`, per-request timeout, SDK retries off (`max_retries=0`). Key from `OPENAI_API_KEY`; if empty, calls fail before any request. Error mapping:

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
- Buttons follow the user's role, but the API enforces every rule.
- Model output is shown as React text (escaped). The SRS is rendered with react-markdown with raw HTML skipped and unsafe URLs removed. `dangerouslySetInnerHTML` is not used.
- Development: Vite (port 5173) proxies `/api` to Django (port 8000), so cookies and CSRF work as same-origin. Serving the built `dist/` in production is described in the setup guide (task 12).
- Tests: Vitest + Testing Library with a fake fetch (`src/test/fakeApi.ts`); no backend needed.
