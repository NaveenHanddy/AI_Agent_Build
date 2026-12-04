# Stage 1 architecture

React UI -> Django Ninja API -> Celery task (Redis) -> LangGraph requirement graph -> model interface -> OpenAI
                      \-> PostgreSQL

## Folders
- backend/config: settings, API root, error shape
- backend/common: shared abstract models (timestamps)
- backend/accounts: users, login
- backend/projects: projects, members
- backend/requirements: inputs, versions, SRS, approval
- backend/agents: agent_executions table; requirement_agent/: graph, prompts, schemas
- backend/ai_models: provider interface, OpenAI client, fake client, usage logging
- frontend/: React + TypeScript
- tests/

## Decisions
- Auth: Django session authentication with CSRF protection.
- Analysis runs asynchronously; the UI polls run status.
- Provider interface: `generate(messages, schema, model, timeout) -> (parsed_output, usage)`.
- Model names come from configuration, never from code: the active `ai_model_config` row for a purpose. `manage.py seed_model_config` creates it from `OPENAI_MODEL` (safe to rerun). Without it, calls fail with a message that says to run the command.

## Model interface (backend/ai_models)
- Agents call only `ai_models.service.generate(purpose, messages, schema, execution, timeout=None)`. It looks up the active config, calls the provider, validates the output against the Pydantic schema, and records one `ai_model_usage` row for every call, including failed ones.
- Providers implement `ModelProvider.generate(messages, schema, model, timeout) -> (parsed_output, usage)` and are listed in `ai_models.registry.PROVIDERS`.
- Errors subclass `ModelError` with a `code` and a user-readable `message`. `ModelTimeout`, `ModelRateLimited` and `ModelUnavailable` are `temporary` (retried in task 5). `ModelOutputError` (bad JSON or schema mismatch) carries `errors` to send back to the model on the one allowed retry. `ModelConfigError` means no active config or an unknown provider.
- Tests use `FakeProvider` (`ai_models/providers/fake.py`), installed for every test by `tests/conftest.py`. The real registry never contains it.
- Default timeout: `AI_MODEL_TIMEOUT_SECONDS` (60).
- Retries: up to 3 with backoff for temporary errors; then mark the run failed with a readable message.
- Ollama is not built in Stage 1; the interface must allow adding it.
- A run saves its state after each step so it can resume. A crashed worker's run is marked interrupted and can be restarted by the user.
