# Stage 1 architecture

React UI -> Django Ninja API -> Celery task (Redis) -> LangGraph requirement graph -> model interface -> OpenAI
                      \-> PostgreSQL

## Folders
- backend/config: settings, API root, error shape
- backend/common: shared abstract models (timestamps)
- backend/accounts: users, login
- backend/projects: projects, members
- backend/requirements: inputs, versions, SRS, approval
- backend/agents/requirement_agent: graph, prompts, schemas
- backend/ai_models: provider interface, OpenAI client, fake client, usage logging
- frontend/: React + TypeScript
- tests/

## Decisions
- Auth: Django session authentication with CSRF protection.
- Analysis runs asynchronously; the UI polls run status.
- Provider interface: `generate(messages, schema, model, timeout) -> (parsed_output, usage)`.
- Model names come from configuration, never from code.
- Retries: up to 3 with backoff for temporary errors; then mark the run failed with a readable message.
- Ollama is not built in Stage 1; the interface must allow adding it.
- A run saves its state after each step so it can resume. A crashed worker's run is marked interrupted and can be restarted by the user.
