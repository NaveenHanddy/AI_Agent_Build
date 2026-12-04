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
