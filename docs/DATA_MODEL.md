# Data model
Stage 1 tables are built. Stage 2 tables are built. Stage 3 tables (below) are the design for tasks 27–53; each task builds its own, and may adjust details in its plan.
All tables have id, created_at, updated_at.

| Table | Key fields |
|---|---|
| users | Custom Django user (`accounts.User`): username, email (both unique, case-insensitive), password hash |
| projects | name, description, owner, status (active, archived) |
| project_members | project, user, role (owner, editor, viewer); one row per user per project; the owner also has an owner row |
| project_requirements | project, raw_text (original, never edited), created_by |
| requirement_versions | project, number (1, 2, ... per project), source_input, based_on (the version an edit started from), status (draft, approved), content (JSON: overview, modules, dependencies, assumptions, clarification_questions; the requirements themselves are requirement_items), created_by |
| requirement_items | version, position, code (FR-001), type, module, title, description, priority, source, status (active, removed), acceptance_criteria, metric, target, unit (measurable target of a non-functional item, AR-10; blank for other types and for older NFRs that still need one) |
| srs_documents | version (one per version), markdown; saved when the version is approved |
| agent_executions | project, agent (which agent; `requirement_analysis` in Stage 1), created_by (who started it), input, status (pending, running, succeeded, failed, cancelled, interrupted), step, state, error, prompt_version, model (provider/model), input_hash (task 18: sha256 of the assembled input, prompt version and model; indexed), started_at, finished_at |
| ai_model_config | provider (a name in `settings.MODEL_PROVIDERS`: openai, anthropic, gemini, groq or a custom one), model, purpose, active (at most one active row per purpose) |
| ai_model_usage | execution or eval_run (exactly one; database check), provider, model, purpose, input_tokens, output_tokens, duration_ms, status (success, error), error_code; one row per model call, failures included |
| agent_eval_runs | agent, prompt_version, provider, model, started_by (operating-system user), status (running, finished, failed), cases_total, cases_passed, checks_total, checks_passed, results (JSON: per case, its attempts, tokens and each check's name, result and detail), input_tokens, output_tokens, finished_at; not tied to a project (docs/TESTING.md) |
| approvals | kind (requirement, architecture, database), requirement_version or design_version (exactly one, matching `kind`: a database check), user, decision (approved, rejected), comment (tasks 19, 20) |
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
| design.edited, design.approved, design.rejected | actor | `design_id`, `kind`, `number` |
| design.draft_created | actor | `design_id`, `kind`, `number`, `based_on_number` (an edit of an approved design) |
| design.marked_stale | none | `design_id`, `kind`, `number`, `sections` (count) |
| workflow.gate_skipped | none (worker) | `workflow_id`, `task` |
| workflow.started | actor | `workflow_id`, `template`, `requirement_version_id` |
| workflow.waiting_approval | none (worker) | `workflow_id`, `task` |
| workflow.gate_approved, workflow.gate_rejected | owner | `workflow_id`, `task` |
| workflow.task_retried | none (worker) | `workflow_id`, `task`, `attempt` |
| workflow.succeeded, workflow.failed | none (worker) | `workflow_id`, `task` (failed only; the readable error stays on the run) |
| workflow.cancelled, workflow.resumed | actor (none when a step was cancelled) | `workflow_id`, `task` (when a step was cancelled) |
| context.added, context.updated, context.deactivated | actor | `entry_id`, `kind`, `fields` (changed field names; not for added) |
| version.exported | actor | `version_id`, `number`, `format` (docx or pdf), `draft` |
| version.draft_created | actor | `version_id`, `number`, `based_on_number` (an edit of an approved version) |

## Stage 2 tables (planned)
| Table | Task | Key fields |
|---|---|---|
| requirement_items (new fields) | 15 | metric, target, unit (blank except for non_functional) |
| requirement_files | 16 (built) | project, uploaded_by, original_name (display only, never used as a path), content_type (detected from the bytes), size_bytes, sha256, storage_path (generated: `<project_id>/<uuid>` under `MEDIA_ROOT`), characters, extracted_input (the project_requirements row holding its text). Only files whose text was extracted are stored: a rejected upload leaves no row and no file, only an audit entry. |
| project_context | 18 (built) | project, kind (requirements, architecture_decision, standard, technology), title (≤ 200), content (≤ 20,000), source_requirement_version or source_design_version (null for entries people write), active, created_by. At most 200 active entries per project. |
| agent_executions (new field) | 18 (built) | input_hash: sha256 of the agent's assembled input (source version ids, context, prompt version, model) |
| workflow_runs | 19, 22 (built) | project, template (`design`, `design_update`), status (pending, running, waiting_approval, succeeded, failed, cancelled), input (JSON: requirement_version_id, and for `design_update` the changed codes), created_by, started_at, finished_at, error |
| agent_tasks | 19 (built) | workflow_run, key (unique per run, e.g. `architecture`), kind (agent, approval_gate), agent (registry name; blank for gates), depends_on (list of keys), position, status (blocked, ready, running, waiting_approval, succeeded, failed, cancelled), attempts, max_attempts (default 2), execution (latest agent_executions row), output (JSON: design_version_id), error |
| design_versions | 20–22 (built) | project, kind (architecture, database), number (1, 2, ... per project and kind), status (draft, approved), based_on (same kind), requirement_version (the approved one it was made from), architecture_version (for kind database: the approved architecture used), content (JSON, validated by the kind's schema in docs/DESIGN_AGENTS.md), stale_sections (JSON: [{section (an id, or `document`), reason, requirement_codes, scope (document only: additions or all)}]; set on approved designs by change requests), execution (the run that produced it; null for an edit), created_by |
| approvals (changed) | 19, 20 (built) | kind (requirement, architecture, database), decision (approved, rejected), comment, user, and exactly one subject: requirement_version or design_version. Stage 1 rows became kind `requirement` (migration `requirements.0005`, a rename that keeps them). |

## Stage 2 rules (planned)
- **Design versions** follow the requirement-version rules: an approved one is read-only, editing it creates a new draft based on it, and a draft is edited in place. Section ids (CMP-, INT-, INF-, DEC-, ENT-, TBL-) are assigned by the application, kept across versions and never reused.
- **Approval scope.** A design version is approved only if its requirement version (and, for a database design, its architecture version) is still the latest approved one. Otherwise it's stale and must be updated first (task 22).
- **Approvals table check:** `approvals` has a database check that exactly one subject is set and that it matches `kind`. Only the project owner approves or rejects. Rejecting a design version cancels the workflow that is waiting on it.
- **Workflows:** one workflow run per project may be pending, running or waiting for approval (a partial unique index). An analysis may not start while a workflow is pending or running, and a workflow may not start while an analysis is active; an analysis may run while a workflow waits for approval.
- **Measurable NFRs (AR-10):** an analysis with prompt v2 must give every active non_functional item a metric and a target. Older versions stay valid. An NFR without a target is shown as "needs a target", and the version can't be approved until every active NFR has one.
- **Project context** is written automatically when a requirement or design version is approved (its summary and decisions), and by editors (standards, technology). Editing a context entry never changes the version it came from.
- **Uploads** are kept after extraction, and are deleted only with their project.
- **Exports** (DOCX, PDF) are built when requested from the frozen SRS and not stored.

## Stage 3 tables (planned)
The design for tasks 27–53 (docs/TASKS.md); each task builds its own tables and may adjust details in its plan.

| Table | Task | Key fields |
|---|---|---|
| projects (new fields) | 27 (built: mode, thresholds), 28, 38 | mode (`test_existing`; `build_new` later), code_to_cloud (default false; owner only), major_change_files (default 10, 1 to 1,000), major_change_lines (default 300, 1 to 100,000; database checks on both ranges), token_budget_monthly (default from the environment; 0 means no model calls) |
| approvals (changed) | 27 (registry, built), 32, 44, 45 | Subject types are registered in `workflows/subjects.py` (task 27). Each later task adds its column, its kinds and its part of the database check: push_request with kind `push` (32); change_set with `code_change`, `test_change`, `migration`, `destructive` (44); fix_limit with `fix_limit` (45). Exactly one subject, matching the kind; existing rows kept |
| agent_executions (new fields) | 28 | skills (JSON: `[{name, version}]`, such as the stack profile and agent instructions, AR-07), commit_sha; the input hash includes both |
| workflow_runs (changed) | 35 | template adds `test_existing`; input holds workspace_id, commit_sha and whether a push is wanted |
| agent_tasks (changed) | 27 (built: subject), 35, 46 | subject (JSON, gates: `{type}` from the template, `{type, id}` once waiting; migration `workflows.0002` fills it for existing gates); kind adds `system`; group (repeating group name, blank otherwise), attempt (1, 2, 3) |
| workspaces | 30, 31 | project (one per project), kind (`git`, `local_folder`), source (GitHub URL, or the folder path for display), default_branch, protected_branches (list), head_sha, size_bytes, file_count, status (connecting, ready, failed, deleted), error, stack_profile, stack_profile_version, overrides (JSON: commands or image set by a person), created_by |
| git_credentials | 32 | workspace, token_encrypted, scopes_note, expires_at, created_by; the token is never returned by the API or logged |
| sandbox_runs | 29 | execution or agent_task, image, command_name, argv (JSON, no secrets), network (bool), limits (JSON), exit_code, timed_out, duration_ms, stdout_excerpt, stderr_excerpt (capped and masked) |
| test_runs | 35 | workspace, commit_sha, kind (`baseline`, `retest`, `final`), workflow_run, status, totals (passed, failed, errors, skipped), duration_ms |
| test_results | 35 | test_run, name, file, status (passed, failed, error, skipped), duration_ms, message_excerpt (masked) |
| scan_findings | 36 | workflow_run, commit_sha, tool (`trivy`, `gitleaks`, `semgrep`, a linter name), kind (`vulnerability`, `licence`, `secret`, `code`, `lint`), severity, location (package or file and line), rule, detail (a secret finding never stores the secret) |
| defects | 42 | project, workflow_run, title, status (open, fixed, given_up, accepted), root_cause, affected_files (list), failing_tests (list), attempts, requirement_codes |
| change_sets | 44 | workspace, workflow_run, defect (null for test changes), kind (`fix`, `test_change`), branch, base_sha, head_sha, files_changed, lines_changed, protection_result (JSON), gate_reasons (list: major, dependency, ci, build, config, migration, destructive), reason, status (proposed, approved, rejected, kept) |
| push_requests | 32 | workspace, branch, head_sha, status (waiting, approved, rejected, pushed, failed), pushed_at, error |
| fix_limits | 45 | defect, workflow_run, attempts, decision (blank, accept, retry, stop) |
| tool_calls | 39 | execution, step, tool, arguments (JSON without file contents), allowed, result_size, duration_ms |
| reports | 35, 47 | project, workflow_run, kind (`baseline`, `before_after`, `final`), markdown |
| trace_links | 47 | project, requirement_code, target_type (`file`, `commit`, `test`, `defect`), target |
| code_chunks | 48 | workspace, commit_sha, path, symbol, start_line, end_line, text, search_vector (PostgreSQL full-text, indexed) |

## Stage 3 rules (planned)
- **Isolation:** every new table is reached through its project, and every query is filtered by the user's project access. Workspace paths are generated from ids, never from names or URLs.
- **The workspace is never written by a baseline:** installs run on a throwaway copy; change sets live on platform branches.
- **Change sets** are kept only when protection passed and any needed gate was approved. A test change is always its own change set with a reason.
- **Fix attempts:** at most 3 per defect, then a fix-limit decision by a person.
- **Token budgets:** model calls for a workflow run and for the project in the current month are summed from `ai_model_usage`; a call that would exceed either stops the step with a readable message.
- **Retention:** workspaces stay until the project is archived or the owner deletes them; temporary run directories are removed after 7 days; results, reports and findings stay with the project.
- **Audit actions (planned):** `workspace.connected`, `workspace.deleted`, `workspace.override_set`; `git.branch_created`, `git.push_requested`, `git.pushed`, `git.push_refused` (with the rule that refused it); `credential.added`, `credential.removed` (never the token); `project.code_to_cloud_changed` (`from`, `to`); `project.budget_changed`; `sandbox.timed_out`; `change.proposed`, `change.rejected_by_test_protection`, `change.approved`, `change.rejected`; `fix.limit_reached`, `fix.limit_decided`; `report.created`. Details hold ids, names and counts only: never code, diffs, logs, tokens or model output.

## Later stages
Permissions, skills as editable records and agent-skill links, reviews, security reports, deployments, pgvector embeddings for code_chunks.
