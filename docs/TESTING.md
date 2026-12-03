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
