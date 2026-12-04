# Stage 1 data model
All tables have id, created_at, updated_at.

| Table | Key fields |
|---|---|
| users | Custom Django user (`accounts.User`): username, email (both unique, case-insensitive), password hash |
| projects | name, description, owner, status (active, archived) |
| project_members | project, user, role (owner, editor, viewer); one row per user per project; the owner also has an owner row |
| project_requirements | project, raw_text (original, never edited) |
| requirement_versions | project, number, source_input, status (draft, approved), content (JSON), created_by |
| requirement_items | version, code (FR-001), type, title, description, priority, source, status, acceptance_criteria |
| srs_documents | version, markdown |
| agent_executions | project, input, status, step, state, error, prompt_version, model, started_at, finished_at |
| ai_model_config | provider, model, purpose, active (at most one active row per purpose) |
| ai_model_usage | execution, provider, model, purpose, input_tokens, output_tokens, duration_ms, status (success, error), error_code; one row per model call, failures included |
| approvals | version, user, decision, comment |
| audit_logs | user, project, action, details |

## Rules
- Cost tracking is deferred: Stage 1 records tokens only, no prices or costs.
- An approved version is read-only. Editing it creates a new draft.
- Item codes stay the same across versions and are never reused.

## Later stages
Permissions, workflow runs and checkpoints, architecture documents, repositories, defects, skills, agent-skill links, tools, test cases and results, reviews, security reports, deployments.
