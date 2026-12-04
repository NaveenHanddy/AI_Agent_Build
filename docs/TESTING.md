# Testing
- Pytest and pytest-django; Playwright for the main user journey.
- A fake model provider returns fixed responses, including bad JSON, timeouts and rate limits.

## Must cover
- A user cannot see another user's project.
- Invalid model output is never saved as a version.
- API failure leaves a readable failed run that can be retried.
- Editing an approved version creates a new draft.
- A cancelled run stops.
- Usage is recorded for every model call.

## Journey
Register, create project, submit text, review draft, edit, approve, view SRS.

`tests/e2e/test_journey.py` runs it in headless Chromium, then checks the owner's Activity tab and logs out. It fails on any uncaught page error or unexpected console error.
- It is opt-in: plain `pytest` skips it (`-m "not e2e"` in pytest.ini). Run it with `pytest -m e2e`.
- One-time setup: `cd frontend && npm install`, then `playwright install chromium` in the virtualenv.
- How it runs: pytest-django's `live_server` (test database, Celery eager, the fake provider) serves the API. The fixture builds the frontend and serves it with `vite preview` on a free port, proxying `/api` to the live server (`API_TARGET`), so the browser sees one origin as in development. No Redis and no real model.
- Playwright's sync API keeps an event loop in the test thread, so `DJANGO_ALLOW_ASYNC_UNSAFE` is set while the e2e session runs and removed afterwards. It is never set for other tests.

## Frontend
Vitest and Testing Library, with `fetch` replaced by a fake API (`frontend/src/test/fakeApi.ts`). Run with `cd frontend && npm test`.

## Agent evaluations (AR-01)
Rerun them after **every prompt or model change**, and compare with the previous run before merging the change.

```bash
python backend/manage.py run_agent_evals                  # all cases, asks before calling the model
python backend/manage.py run_agent_evals --case tea_shop --case personal_data --yes
python backend/manage.py run_agent_evals --yes --fail-under 0.8   # exit code 1 below 80% of checks
```
- **Model:** it uses the active `ai_model_config`, like real runs. With OpenAI that's about 1–2 model calls per case, and the token totals are printed.
- **Cases:** `backend/agents/evals/cases/<agent>/*.json`. Each is a made-up text (only example.com/.org addresses and `sk-test-` keys; a test enforces this) with deterministic checks: `min_items`, `has_item`, `no_item`, `inferred`, `asks_question`, `min_questions`, `nfr_measurable` and `not_in_output`. Every case also checks for valid output within the 2 allowed attempts.
- **How a case runs:** the same steps as a real run (masking, prompt, output schema, `VersionData` validation, one retry with the problems), with nothing saved to a project. Usage rows link to the eval run. The token limit applies per case.
- **Scores:** a case passes when all its checks pass, and the score is the share of checks passed. Each run is saved in `agent_eval_runs` (read-only in the admin) and compared with the previous finished run: the score change and which cases started or stopped passing.
- **`nfr_measurable`** checks that every active NFR has a metric and target (since prompt v2, task 15). Under v1 it looked for a number in the text, so v1 and v2 scores are not directly comparable. No v1 baseline was recorded (the owner skipped it); the first real run sets the baseline.
- **Tests** (`tests/test_agent_evals.py`) cover the checks, case files, runs and the command, using the fake provider only.
