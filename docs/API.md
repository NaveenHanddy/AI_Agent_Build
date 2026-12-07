# API (prefix /api)
Stage 1 and 2 endpoints are built. Stage 3 endpoints (end of this file) are planned; each task builds its own.
| Method and path | Purpose |
|---|---|
| GET /auth/csrf | Set the CSRF cookie |
| POST /auth/register, /auth/login, /auth/logout | Accounts |
| GET /auth/me | Current user |
| GET, POST /projects | List, create |
| GET, PATCH /projects/{id} | View, edit, archive |
| GET, POST /projects/{id}/members | List, add members |
| PATCH, DELETE /projects/{id}/members/{user_id} | Change role, remove member |
| POST /projects/{id}/requirements | Submit raw text |
| POST /projects/{id}/analyses | Start analysis, returns run id |
| GET, POST /projects/{id}/context; PATCH, DELETE /context/{id} | Project context |
| POST, GET /projects/{id}/workflows; GET /workflows/{id}; POST /workflows/{id}/cancel, /resume | Design workflows |
| GET /projects/{id}/approvals | Approval history |
| GET /projects/{id}/designs; GET, PATCH /designs/{id}; GET /designs/{id}/sql; POST /designs/{id}/approve, /reject | Designs |
| GET /analyses/{id} | Status and errors |
| POST /analyses/{id}/cancel | Cancel |
| GET /projects/{id}/versions | Version list |
| GET, PATCH /versions/{id} | Read, edit a draft |
| POST /versions/{id}/approve | Approve |
| GET /versions/{id}/srs | SRS markdown |
| GET /versions/{id}/export?format=docx\|pdf | SRS as Word or PDF |
| GET /projects/{id}/usage | Token usage and run history |

Errors: {"error": {"code": "...", "message": "..."}}. Return 404 for projects the user cannot access.

## Authentication
Django session cookie plus CSRF. Every endpoint requires a login unless noted (`/health`, `/auth/csrf`, `/auth/register`, `/auth/login` do not).

1. `GET /auth/csrf` returns 204 and sets the `csrftoken` cookie.
2. Send its value in the `X-CSRFToken` header on every POST, PATCH and DELETE, including register and login.
3. Login and register issue a new session and a new CSRF token: read the cookie again afterwards.

| Endpoint | Body | Success | Errors |
|---|---|---|---|
| POST /auth/register | `{username, email, password}` | 201 user, logged in | 403 forbidden (CSRF), 409 conflict, 422 validation_error |
| POST /auth/login | `{login, password}`; `login` is username or email, case-insensitive | 200 user | 401 invalid_credentials, 403 forbidden |
| POST /auth/logout | none | 204 | 401 unauthorized, 403 forbidden |
| GET /auth/me | none | 200 user | 401 unauthorized |

User: `{"id": 1, "username": "alice", "email": "alice@example.com"}`. Usernames cannot contain `@`; usernames and emails are unique ignoring case; emails are stored lower-case. Passwords must pass Django's password validators.

## Projects and members
Roles rank viewer < editor < owner. A user who is not a member gets 404 for every project endpoint, the same as for a project that does not exist. A member without the required role gets 403.

| Endpoint | Role | Body | Success | Errors |
|---|---|---|---|---|
| GET /projects?status=active\|archived | any | none | 200 list (only the user's projects, most recently updated first) | 422 |
| POST /projects | logged in | `{name, description?}` | 201 project; the creator becomes owner | 422 |
| GET /projects/{id} | viewer | none | 200 project | 404 |
| PATCH /projects/{id} | editor for `name`, `description`, `mode`; owner for `status`, `major_change_files`, `major_change_lines` | any of `{name, description, status, mode, major_change_files, major_change_lines}`; `mode` is `test_existing` only; files 1–1,000, lines 1–100,000. Changes are audited as `project.updated` with the field names | 200 project | 403, 404, 409 (archived), 422 |
| GET /projects/{id}/members | viewer | none | 200 list | 404 |
| POST /projects/{id}/members | owner | `{username, role}`, role `editor` or `viewer` | 201 member | 403, 404 (project or user), 409 (already a member), 422 |
| PATCH /projects/{id}/members/{user_id} | owner | `{role}` | 200 member | 403, 404, 409 (target is the owner), 422 |
| DELETE /projects/{id}/members/{user_id} | owner | none | 204 | 403, 404, 409 (target is the owner) |

Project: `{"id", "name", "description", "status", "owner": {"id", "username"}, "role", "mode", "major_change_files", "major_change_lines", "created_at", "updated_at"}`; `role` is the current user's role. `mode` is `test_existing` (task 27); a change above either threshold needs the owner's approval (task 44).
Member: `{"user": {"id", "username"}, "role", "created_at"}`. Member emails are not exposed.

Rules:
- Each project has exactly one owner, its creator. The owner role cannot be assigned, changed or removed through the API.
- An archived project is read-only: only the owner can change `status` back to `active` (optionally with name or description in the same request).
- Deleting projects is not in Stage 1.
- Backend code reads project data only through `projects.access` (`projects_for_user`, `get_membership`).

## Requirements and versions
| Endpoint | Role | Body | Success | Errors |
|---|---|---|---|---|
| POST /projects/{id}/requirements | editor | `{text}` | 201 `{id, project_id, text, created_by, created_at}` | 403, 404, 409 (archived project), 422 (blank or longer than `REQUIREMENT_MAX_CHARS`, default 50000) |
| GET /projects/{id}/versions | viewer | none | 200 list, newest first: `{id, project_id, number, status, source_input_id, item_count, created_by, created_at, updated_at}`; `item_count` counts active items | 404 |
| GET /versions/{id} | viewer of its project | none | 200 version with `content` and `items` in order | 404 |

Version: `{"id", "project_id", "number", "status": "draft"|"approved", "source_input_id", "content": {overview, modules, dependencies, assumptions, clarification_questions}, "items": [...], "created_by", "created_at", "updated_at"}`.
Item: `{"code", "type", "module", "title", "description", "priority", "source", "status": "active"|"removed", "acceptance_criteria": [...], "metric", "target", "unit"}`. `metric`, `target` and `unit` apply to non-functional items (metric and target together, or neither); they are cleared on other types.

### Requirement files (task 16)
| Endpoint | Role | Body | Success | Errors |
|---|---|---|---|---|
| POST /projects/{id}/requirement-files | editor | multipart form, field `file`: PDF, DOCX, Markdown or UTF-8 text, at most `REQUIREMENT_FILE_MAX_BYTES` (10 MB) | 201 `{file, requirement}`: the extracted text is saved as a requirement input, so the next analysis uses it | 400 (malformed multipart), 403, 404, 409 (archived project), 413 `too_large`, 415 `unsupported_type` (including macro-enabled Word files), 422 (no file, no text found such as a scanned PDF, password-protected or damaged file, too many pages, or text longer than `REQUIREMENT_MAX_CHARS`) |
| GET /projects/{id}/requirement-files | viewer | none | 200 list, newest first | 404 |
| GET /requirement-files/{id}/download | viewer of its project | none | 200 the original bytes as an attachment. PDF and DOCX keep their type; Markdown and text are `text/plain; charset=utf-8` | 404 (no access, or the stored file is missing) |

File: `{"id", "project_id", "name", "content_type", "size_bytes", "sha256", "characters", "requirement_id", "uploaded_by", "created_at"}`. An existing SRS is uploaded like any other document and re-analysed; its FR/NFR codes are not imported.

Requirement text is stored exactly as sent and never edited. Versions are created by an analysis or by editing an approved version.

## Editing, approval and SRS
| Endpoint | Role | Body | Success | Errors |
|---|---|---|---|---|
| PATCH /versions/{id} | editor | `{content, items, updated_at?}`: the full version. Existing items keep their `code`; items without one are new and get the next code. | 200 the same draft, changed in place; 201 a new draft when the version was approved | 403, 404, 409 (archived project, or `updated_at` no longer matches), 422 (invalid data, with the problems in the message) |
| POST /versions/{id}/approve | owner | `{comment?}` | 200 the approved version | 403, 404, 409 (already approved, archived project), 422 (no active items, or active non-functional items without a metric and target: the message names their codes) |
| GET /versions/{id}/srs | viewer | none | 200 `{version_id, number, status, markdown}` | 404 |
| GET /versions/{id}/export?format=docx\|pdf | viewer | none | 200 the SRS as an attachment `<project>-SRS-v<n>.docx\|pdf` (`-draft` added for drafts), with `no-store` and a sandboxing Content-Security-Policy. An approved version exports its frozen SRS; a draft is rendered now and marked DRAFT (DOCX: page header and banner; PDF: diagonal watermark and banner). Built on request, never stored; audited as `version.exported` | 404, 422 (missing or unknown `format`) |

- Items left out of an edit are kept with status `removed` (for an approved base, only its active items), so their codes are never reused.
- An approved version is read-only; editing it creates a new draft with `based_on_id` set to it.
- `updated_at` is optional: send the value from GET to get 409 instead of overwriting someone else's change.
- Approving saves an `approvals` row and freezes the SRS markdown in `srs_documents`. A draft's SRS is rendered on request and marked as a draft.
- Each non-functional item in the SRS has a `Target:` line (metric: target unit), or "needs a measurable target" when it has none.
- SRS markdown escapes HTML and markdown syntax from content, but the UI must still render it with raw HTML disabled.

Version responses (list and detail) also have `based_on_id` and `approval` (`{user, decision, comment, created_at}` or null); the detail has `changes` (`{based_on_number, added, removed, changed}` item codes compared with the base version, or null).

## Analyses and usage
| Endpoint | Role | Body | Success | Errors |
|---|---|---|---|---|
| POST /projects/{id}/analyses | editor | `{source_input_id?, answers?: [{question_id, answer}], fresh?: bool}`; default input is the latest submitted text. If an earlier succeeded run of this project had exactly the same input, prompt version and model, its version is reused without a model call, unless `fresh` is true (task 18) | 202 run (`status: "pending"`) | 403, 404 (project or input), 409 (archived, or a run already pending or running), 422 (no text submitted yet, bad answers) |
| GET /analyses/{id} | viewer | none | 200 run | 404 |
| POST /analyses/{id}/cancel | editor | none | 200 run (`cancelled`) | 403, 404, 409 (not pending or running) |
| POST /analyses/{id}/resume | editor | none | 202 run (`pending`) | 403, 404, 409 (not failed, interrupted or cancelled; another run active; archived) |
| GET /projects/{id}/usage | viewer | none | 200 `{totals: {runs, model_calls, input_tokens, output_tokens, duration_ms}, runs: [...]}`; latest 100 runs, newest first, each with its own token counts | 404 |

Run: `{"id", "project_id", "status", "step", "error", "source_input_id", "version_id", "reused_from_run_id", "input_hash", "model", "prompt_version", "created_by", "created_at", "started_at", "finished_at", "model_calls", "input_tokens", "output_tokens"}`. Statuses: pending, running, succeeded, failed, cancelled, interrupted. Poll GET /analyses/{id} until the status is not pending or running; `version_id` is set when it succeeded and `error` is readable when it did not. `reused_from_run_id` names the earlier run whose version was reused (no model call); `input_hash` is the sha256 of the masked input, prompt version and model.

## Project context (task 18)
| Endpoint | Role | Body | Success | Errors |
|---|---|---|---|---|
| GET /projects/{id}/context?include_inactive= | viewer | none | 200 list of entries; active only unless `include_inactive=true` | 404 |
| POST /projects/{id}/context | editor | `{kind: "standard" \| "technology", title (≤ 200), content (≤ 20,000)}` | 201 entry | 403, 404, 409 (archived), 422 (other kind, empty, too long, more than 200 active entries) |
| PATCH /context/{id} | editor | `{title?, content?, active?}` | 200 entry. Changing an automatic entry never changes the version it came from | 403, 404, 409 (archived), 422 |
| DELETE /context/{id} | editor | none | 200 entry with `active: false` (kept for history) | 403, 404, 409 (archived) |

Entry: `{"id", "project_id", "kind", "title", "content", "active", "source_requirement_version_id", "created_by", "created_at", "updated_at"}`. Kinds: `requirements` (written when a requirement version is approved; it replaces the previous one), `architecture_decision` (from approved architectures, task 20), `standard`, `technology`.

## Workflows and approvals (task 19)
| Endpoint | Role | Body | Success | Errors |
|---|---|---|---|---|
| POST /projects/{id}/workflows | editor | `{template: "design" \| "design_update", requirement_version_id}`. `design_update` is a change request (task 22): each step updates the approved design of its kind, changing only its stale sections | 202 workflow run (`pending`); the orchestrator runs it in the worker | 403, 404 (project, or a version of another project), 409 (archived; a workflow pending, running or waiting for approval; an analysis in progress; the version isn't the latest approved), 409 also for `design_update` without an approved architecture, or when the approved designs are already up to date; 422 (other template) |
| GET /projects/{id}/workflows | viewer | none | 200 runs with their tasks, newest first (at most 50) | 404 |
| GET /workflows/{id} | viewer | none | 200 the run with its tasks (the execution log). Reading an active run also notices a step whose worker died | 404 |
| POST /workflows/{id}/cancel | editor | none | 200 run (`cancelled`); the running step's agent run is cancelled | 403, 404, 409 (not pending, running or waiting) |
| POST /workflows/{id}/resume | editor | none | 202 run (`running`): failed and cancelled steps run again (an agent step continues its saved run; a rejected step runs fresh); steps that succeeded are kept | 403, 404, 409 (not failed or cancelled; another workflow or an analysis active; archived) |
| GET /projects/{id}/approvals | viewer | none | 200 `[{id, kind, decision, comment, user, created_at, subject_type, subject_id, subject_number}]`, newest first, every kind; `subject_type` is `requirement_version` or `design_version` (more in Stage 3); `subject_number` is null for a subject without a number | 404 |

Workflow: `{"id", "project_id", "template", "status", "input", "error", "created_by", "created_at", "started_at", "finished_at", "tasks"}`. Statuses: pending, running, waiting_approval, succeeded, failed, cancelled.
Task: `{"key", "kind" (agent, approval_gate), "agent", "depends_on", "status" (blocked, ready, running, waiting_approval, succeeded, failed, cancelled), "attempts", "max_attempts", "error", "output" (e.g. `{design_version_id}`), "subject" (gates: `{type}`, and `{type, id}` once waiting, task 27), "execution": {id, status, step, error, model, prompt_version, input_hash, started_at, finished_at, model_calls, input_tokens, output_tokens} or null}`.
Gates are decided by approving or rejecting the subject they wait on, today a design version (tasks 20 and 21). A gate whose step kept an already approved design (a change request with nothing to change) passes at once. While a workflow is pending or running, POST /projects/{id}/analyses returns 409; an agent run that belongs to a workflow is resumed only through the workflow (409 from /analyses/{id}/resume).

## Designs (tasks 20 and 21)
| Endpoint | Role | Body | Success | Errors |
|---|---|---|---|---|
| GET /projects/{id}/designs?kind=architecture\|database | viewer | none | 200 design summaries, newest first | 404, 422 (other kind) |
| GET /designs/{id} | viewer | none | 200 design | 404 |
| PATCH /designs/{id} | editor | `{content, updated_at?}`: the whole content, validated by the kind's schema and code checks (docs/DESIGN_AGENTS.md). Items keep their `id`; new items have an empty id and get the next one | 200 draft changed in place; 201 new draft based on an approved design | 403, 404, 409 (archived, or `updated_at` is stale), 422 (schema or code checks, unknown id; the message lists up to 10 problems) |
| POST /designs/{id}/approve | owner | `{comment?}` | 200 design (`approved`). Records an approval of the design's kind, writes its decisions and technology stack to the project context (architecture), and releases the workflow gate waiting on it | 403, 404, 409 (archived; already approved; made from an older requirement version or, for a database design, an older architecture; stale sections), 422 (content no longer valid) |
| GET /designs/{id}/sql | viewer | none | 200 the PostgreSQL DDL script as a `text/plain` attachment `<project>-database-v<n>[-draft].sql`, generated from the validated tables (never run by the platform), with `no-store` and a sandboxing Content-Security-Policy | 404, 422 (not a database design) |
| POST /designs/{id}/reject | owner | `{comment?}` | 200 design (stays a draft). Records a rejection; a workflow waiting on it is cancelled (resuming it runs the step fresh) | 403, 404, 409 (archived, already approved) |

Design summary: `{"id", "project_id", "kind", "number", "status", "requirement_version_id", "requirement_version_number", "architecture_version_id", "based_on_id", "execution_id", "stale_sections", "created_by", "created_at", "updated_at"}`. `stale_sections` (task 22) lists `{section, reason, requirement_codes, scope?}`: a section id such as `CMP-002`, or `document` with scope `additions` (new requirement codes) or `all` (the architecture changed). Design: the summary plus `content`, `latest_decision` ({user, decision, comment, created_at} or null), `can_approve`, `approve_blocked_reason`, `prompt_version` and `model` (of the run that made it; blank for an edit).

## Activity (audit log)
| Endpoint | Role | Body | Success | Errors |
|---|---|---|---|---|
| GET /projects/{id}/audit?before= | owner | none | 200 `{entries: [{id, action, user, details, created_at}], next_before}`; newest first, 100 per page; pass `before=<next_before>` for the next page (`next_before` is null on the last page) | 403 (editor, viewer), 404, 422 (`before` < 1) |

Actions and their details are listed in docs/DATA_MODEL.md. Account events (register, login, logout) have no project and are visible only in the Django admin, which is read-only for audit logs.

## Stage 3 (planned)
The design for tasks 27–53 (docs/TASKS.md). Each task fixes the exact request and response shapes in its plan. Every endpoint checks project access (non-members get 404); roles as before: viewers read, editors start and cancel, only owners approve, change privacy, budgets and credentials, and delete workspaces.

| Endpoint | Role | Purpose |
|---|---|---|
| PATCH /projects/{id} | owner for `code_to_cloud`, `token_budget_monthly`; `mode` and the thresholds are built (task 27, see above) | New project settings (task 28, 38). Changing `code_to_cloud` is audited. |
| POST /projects/{id}/workspace | editor | Connect `{kind: "git", url}` (GitHub https) or `{kind: "local_folder", path}` (below the allowed root, at most 500 MB and 50,000 files); 202, connecting runs in the worker (task 30, 31) |
| GET /projects/{id}/workspace | viewer | Status, default branch, head commit, size, stack profile and version, overrides |
| DELETE /projects/{id}/workspace | owner | Delete the workspace and its files |
| PUT /projects/{id}/workspace/overrides | editor | A person's build or test command or Docker image for the stack (task 33) |
| POST, DELETE /projects/{id}/workspace/credential | owner | Save or remove the GitHub token (write only: never returned); GET shows only whether one is set and its expiry (task 32) |
| POST /projects/{id}/workflows | editor | Adds template `test_existing` `{push?: bool}`; 409 without a ready workspace (task 35, 46) |
| GET /projects/{id}/test-runs; GET /test-runs/{id} | viewer | Test runs with totals; one run with its results (task 35) |
| GET /projects/{id}/findings?kind=&tool=&run= | viewer | Scan and lint findings (task 36) |
| GET /projects/{id}/defects; GET /defects/{id} | viewer | Defects with attempts and linked tests (task 42) |
| GET /projects/{id}/change-sets; GET /change-sets/{id} | viewer | Change sets with their diff, protection result and gate reasons (task 44) |
| POST /change-sets/{id}/approve, /reject | owner | Decide a change-set gate `{comment?}` (code change, test change, migration, destructive) |
| GET /push-requests/{id}; POST /push-requests/{id}/approve, /reject | viewer; owner | Decide a push (task 32) |
| POST /fix-limits/{id}/decide | owner | `{decision: "accept" \| "retry" \| "stop", comment?}` after 3 failed attempts (task 45) |
| GET /projects/{id}/reports; GET /reports/{id}; GET /reports/{id}/export?format=docx\|pdf | viewer | Baseline, before/after and final reports (task 47) |
| GET /projects/{id}/code-search?q= | viewer | Full-text search of the code index (task 48) |

Approvals of the new kinds also appear in GET /projects/{id}/approvals, and the gates they decide in the workflow's tasks. Responses never include tokens, and diffs, logs and test messages are shown as untrusted text.
