# Stage 1 data model
All tables have id, created_at, updated_at.

| Table | Key fields |
|---|---|
| users | Custom Django user (`accounts.User`): username, email (both unique, case-insensitive), password hash |
| projects | name, description, owner, status (active, archived) |
| project_members | project, user, role (owner, editor, viewer); one row per user per project; the owner also has an owner row |
| project_requirements | project, raw_text (original, never edited), created_by |
| requirement_versions | project, number (1, 2, ... per project), source_input, based_on (the version an edit started from), status (draft, approved), content (JSON: overview, modules, dependencies, assumptions, clarification_questions; the requirements themselves are requirement_items), created_by |
| requirement_items | version, position, code (FR-001), type, module, title, description, priority, source, status (active, removed), acceptance_criteria |
| srs_documents | version (one per version), markdown; saved when the version is approved |
| agent_executions | project, agent (which agent; `requirement_analysis` in Stage 1), created_by (who started it), input, status (pending, running, succeeded, failed, cancelled, interrupted), step, state, error, prompt_version, model (provider/model), started_at, finished_at |
| ai_model_config | provider, model, purpose, active (at most one active row per purpose) |
| ai_model_usage | execution, provider, model, purpose, input_tokens, output_tokens, duration_ms, status (success, error), error_code; one row per model call, failures included |
| approvals | version, user, decision (approved; rejected is reserved), comment |
| audit_logs | user (null for system events and failed logins), project (null for account events), action, details (JSON); rows are only added, never changed |

## Rules
- Cost tracking is deferred: Stage 1 records tokens only, no prices or costs.
- An approved version is read-only. Editing it creates a new draft based on it. A draft is edited in place.
- Items left out of an edit stay in the version with status `removed`.
- Item codes stay the same across versions and are never reused. The application assigns them per project and type: FR- (functional), NFR- (non_functional), BR- (business_rule), TR- (technical), numbered from 001. An item keeps its code if its type changes.
- An item dropped in a later version stays in that version with status `removed`, so the change and its code remain visible.
- Every version is validated against `requirements.schemas.VersionData` before it is saved (`requirements.services.create_version`). An active functional item needs at least one acceptance criterion.

## Audit log actions
Written by `audit.services.record()` in the same transaction as the action, so a rolled-back action leaves no entry. Details hold ids, numbers, field names and statuses only: never passwords, keys, requirement text, answers, comments, model output or error text. No IP addresses are stored.

| Action | User | Details |
|---|---|---|
| user.registered, user.logged_in, user.logged_out | the user | none |
| user.login_failed | none | `login` (the identifier tried, at most 150 characters) |
| project.created, project.archived, project.restored | actor | none |
| project.updated | actor | `fields` (names of changed fields) |
| member.added, member.removed | owner | `member_id`, `member`, `role` |
| member.role_changed | owner | `member_id`, `member`, `from`, `to` |
| requirement.submitted | actor | `requirement_id`, `characters` |
| analysis.started | actor | `run_id`, `requirement_id`, `answers` (count) |
| analysis.cancelled | actor | `run_id`, `step` |
| analysis.resumed | actor | `run_id`, `previous_status`, `step` |
| analysis.succeeded | none (worker) | `run_id`, `step`, `version_id` |
| analysis.failed, analysis.interrupted | none (worker) | `run_id`, `step` (the readable error stays on the run) |
| version.edited, version.approved | actor | `version_id`, `number` |
| version.draft_created | actor | `version_id`, `number`, `based_on_number` (an edit of an approved version) |

## Later stages
Permissions, workflow runs and checkpoints, architecture documents, repositories, defects, skills, agent-skill links, tools, test cases and results, reviews, security reports, deployments.
