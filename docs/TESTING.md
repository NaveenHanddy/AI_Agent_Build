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

**Every form or panel that shows an error follows these rules, each with a test:**
- **Placement:** the error goes in `FormError` (`components/common.tsx`), whose space is always kept, so a message appearing never moves the fields or buttons. In a row of buttons it comes after them. `ErrorMessage` is only for an error that replaces the whole view, such as a page that failed to load.
- **Clearing:** editing any field clears the error, because it described the values that were sent. Put `onInput` on the form or section. Switching tab or mode, or opening or closing an editor, clears it too.
- **Wording:** messages are readable sentences, never a bare HTTP code. A reply that isn't the API's JSON is reported as "The API server didn't answer as expected", which points to Troubleshooting in SETUP.md.

## Agent evaluations (AR-01)
Rerun them after **every prompt or model change**, and compare with the previous run before merging the change.

```bash
python backend/manage.py run_agent_evals                  # requirement agent, asks before calling the model
python backend/manage.py run_agent_evals --case tea_shop --case personal_data --yes
python backend/manage.py run_agent_evals --yes --fail-under 0.8   # exit code 1 below 80% of checks
python backend/manage.py run_agent_evals --agent architecture_design
python backend/manage.py run_agent_evals --agent database_design --case orders_products
```
- **Model:** it uses the active `ai_model_config`, as real runs choose it (the design agents fall back to the `requirement_analysis` model, like their real runs). The run saves the provider and model it actually used. With OpenAI that's about 1–2 model calls per case, and the token totals are printed.
- **Cases:** `backend/agents/evals/cases/<agent>/*.json`, made-up data only (only example.com/.org addresses and `sk-test-` keys; a test enforces this for every agent). Every case also checks for valid output within the 2 allowed attempts.
  - **requirement_analysis** (10 cases): a requirement text; checks `min_items`, `has_item`, `no_item`, `inferred`, `asks_question`, `min_questions`, `nfr_measurable`, `not_in_output`.
  - **architecture_design** (5 cases: tea_shop, fixed_stack, payment_provider, performance_target, prompt_injection): approved requirements and project context; checks `has_component` / `no_component` (keywords, optional component `kind`), `has_integration` / `no_integration`, `stack_choice` (keywords, optional `layer` and `source`), `traced`, `asks_question` (open questions), `not_in_output`.
  - **database_design** (5 cases: orders_products, soft_delete_audit, unique_constraint, prompt_injection, secret_masking): the same plus a fixed architecture, which must pass the architecture checks when the case loads, so a database score never depends on the architecture agent. Checks `has_table` / `no_table`, `has_entity` / `no_entity`, `foreign_key` (`from_table` and `to_table` keywords), `unique` (a column's flag or a unique index; not the primary key), `has_column` (exact table names in `tables`, so junction tables can be left out; every table when empty), `traced`, `asks_question`, `not_in_output`.
  - **`traced`:** `code` serves something in `sections` (all of the agent's sections when empty) or, unless `allow_uncovered` is false, is listed in `uncovered_requirements` with a reason.
- **How a case runs:** the same steps as a real run, with nothing saved to a project. For the requirement agent: masking, prompt, output schema, `VersionData` validation, one retry with the problems. For a design agent: its input is built in memory in the shape `context.build_for` returns, then its own render function, masking, prompt version, schema and code checks (`designs.services.check_content`: Mermaid rules, foreign-key consistency, traceability), with one retry with the problems. Usage rows link to the eval run. The token limit applies per case.
- **Adding an agent:** put its cases in `cases/<agent>/` and an `eval_set.py` in its package (see `agents/architecture_agent/eval_set.py`) that registers the agent and its check types with `agents.evals.registry`. The runner finds it; an `eval_set.py` that fails to import stops every run with an error naming the file.
- **Not evaluated:** change-request runs (prompt `design-update-v1`).
- **Scores:** a case passes when all its checks pass, and the score is the share of checks passed. Each run is saved in `agent_eval_runs` (read-only in the admin) and compared with the previous finished run: the score change and which cases started or stopped passing.
- **`nfr_measurable`** checks that every active NFR has a metric and target (since prompt v2, task 15). Under v1 it looked for a number in the text, so v1 and v2 scores are not directly comparable. No v1 baseline was recorded (the owner skipped it); the first real run sets the baseline.
- **Tests** use the fake provider only. `tests/test_agent_evals.py` covers the requirement agent's checks, case files, runs and the command. `tests/test_agent_evals_registry.py` replays `tests/fixtures/requirement_eval_baseline.json` (recorded before check types became pluggable) and must give the same labels and results, and covers discovery. `tests/test_design_evals.py` covers the design agents' cases, checks, retries, masking, data blocks, model choice and the command.
