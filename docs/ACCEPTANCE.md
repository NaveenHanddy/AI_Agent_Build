# Stage 1 acceptance check

Checked on 2026-12-04 against SRS section 13, which 16.1 says covers Stage 1 only, plus the Stage 1 added requirements in 16.4 (AR-02, AR-05, AR-06, AR-07, AR-08).

**Evidence:**
- **Backend:** 327 tests (`pytest`).
- **Frontend:** 40 tests (`cd frontend && npm test`).
- **Browser journey:** one e2e test (`pytest -m e2e`).

The test names below are pytest functions in `tests/`, unless marked as a frontend file. No test calls a real model.

## Section 13
| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Users can create and manage projects | Met | `projects/api.py`; test_projects.py (create, list, filter, edit, archive and restore, members and roles); the Projects screen and the Settings and Members tabs; e2e journey |
| 2 | Users can submit software requirements | Met | `POST /projects/{id}/requirements`; test_requirements.py `test_owner_and_editor_can_submit_text`, `test_text_size_is_limited`, `test_submitted_text_is_never_edited`; the Requirements tab |
| 3 | The Requirement Agent can analyse requirements | Met | LangGraph graph in `agents/requirement_agent/`; `test_successful_run_saves_a_draft_version`, `test_start_runs_analysis_and_status_reports_result`; e2e journey |
| 4 | Structured SRS documentation is generated | Met | `requirements/srs.py`; `test_srs_structure`, `test_approve_records_approval_and_freezes_srs`, `test_srs_escapes_html_and_markdown_from_content`; the SRS tab with download; frontend `srs.test.tsx` |
| 5 | Generated requirements can be reviewed and modified | Met | `PATCH /versions/{id}`; test_versions.py (edit in place, removed items, conflicts); the review and edit screen; frontend `review.test.tsx`; e2e journey |
| 6 | Requirement versions are maintained | Met | Versions numbered per project, approved versions read-only, edits to them become new drafts, stable item codes; `test_editing_an_approved_version_creates_a_new_draft`, `test_codes_are_never_reused_after_removal`, `test_version_history_shows_lineage_approval_and_changes` |
| 7 | Analysis results are saved in PostgreSQL | Met | `requirement_versions`, `requirement_items`, `agent_executions`, `srs_documents` (docs/DATA_MODEL.md). Tests run against PostgreSQL. |
| 8 | OpenAI works through a configurable interface | Met | `ai_models.service.generate` with providers chosen by `ai_model_config`, and `seed_model_config`; `test_active_config_is_used_over_inactive_ones`, `test_seed_switches_model_and_can_switch_back`, test_openai_provider.py; `test_only_ai_models_imports_provider_sdks` |
| 9 | AI usage and execution history are recorded | Met | `ai_model_usage` (one row per call, failures included), `agent_executions` (steps, status, model, prompt version), `audit_logs`; `test_every_call_is_recorded`, `test_project_usage_lists_runs_and_totals`, test_audit.py; the Usage and Activity tabs |
| 10 | API failures are handled gracefully | Met | Typed errors, retries with backoff, readable failed runs that can be resumed, time and token limits; `test_api_failure_leaves_readable_run_that_can_be_resumed`, `test_temporary_errors_are_retried_until_success`, `test_permanent_errors_are_not_retried`, `test_time_limit_fails_the_run` |
| 11 | Runs on Ubuntu | Met | Built and tested on Ubuntu 24.04. The docs/SETUP.md install was rerun from a clean copy (server packages, `npm ci`, build, `check --deploy`, `collectstatic`, Gunicorn). The nginx config was checked and run with Ubuntu's nginx 1.24 in front of Gunicorn. |
| 12 | The architecture supports adding agents | Met | `agent_executions.agent` plus `agents.registry` (agent name to runner); the Celery task dispatches by name; `test_runs_record_their_agent_and_use_its_runner`, `test_run_for_an_unknown_agent_fails_readably` |
| 13 | Model integration supports future Ollama | Met (interface only, by design) | A provider is a `ModelProvider` registered by name in `ai_models.registry` and selected per purpose in `ai_model_config`. An Ollama provider needs no change elsewhere. Building it is Stage 5 (16.3). |
| 14 | Project data is isolated | Met | Every project query goes through `projects.access` (non-members get 404); `test_outsider_gets_404_for_everything`, `test_member_of_one_project_cannot_read_another_projects_version`, `test_usage_is_isolated_per_project`, `test_only_owners_read_the_log` |
| 15 | Previously saved work can be resumed | Met | Versions, drafts and runs are saved. Failed, cancelled or interrupted runs resume from their last saved step; `test_resume_reuses_saved_output_without_a_model_call`, `test_resume_continues_from_masked_text`, `test_stale_running_run_is_marked_interrupted_and_can_be_resumed` |

## Section 16.4, Stage 1 added requirements
| ID | Requirement | Status | Evidence |
|---|---|---|---|
| AR-02 | Schema-validated structured output | Met | Pydantic `AnalysisOutput` validates in `ai_models.service`, and `VersionData` validates before save; `test_invalid_output_twice_fails_and_saves_nothing`, `test_invalid_data_is_never_saved` |
| AR-05 | Input is untrusted data | Met | Text is wrapped in `<requirements>`, and copies of the tags are neutralised; no tools or code execution; `test_user_text_cannot_close_the_data_block`. The UI escapes model output and skips raw HTML in the SRS (frontend `srs.test.tsx`). |
| AR-06 | Limits on steps, retries, tokens and run time; users can cancel | Met | One output retry, `AI_MODEL_MAX_RETRIES`, `AGENT_MAX_TOKENS_PER_RUN`, `AGENT_RUN_TIME_LIMIT_SECONDS`, cancel; `test_token_limit_stops_the_run`, `test_cancel_during_model_call_stops_the_run`, `test_cancel_just_before_save_wins` |
| AR-07 | Record prompt, model and skill version for every output | Met for Stage 1 | `prompt_version` and `model` are saved on every run, and each `ai_model_usage` row records its model. Skills arrive in Stage 3, so there is no skill version yet. |
| AR-08 | Define what may go to cloud models; mask secrets and personal data | Met, with a caveat | `masking.py` masks private keys, tokens, known API key formats, labelled passwords and secrets, emails, card numbers and phone numbers before any call (docs/REQUIREMENT_AGENT.md); `test_secrets_and_personal_data_never_reach_the_model`. Masking is pattern-based: review it before sending real customer data (docs/SECURITY.md). |

## Known limits (not Stage 1 defects)
- **Costs:** not calculated; tokens only (docs/DATA_MODEL.md).
- **Ollama and model routing:** Stage 5.
- **PDF, DOCX and SRS file input (AR-09) and PDF export:** Stage 2.
- **Masking** can miss personal data that has no fixed pattern, such as names, addresses and bank account numbers.
- **Not yet checked by the project owner:** the setup steps that need the real `.env` (an OpenAI call with a real key). See "Owner checklist" below.

## Owner checklist
Run these with your own `.env` and record the date here:
1. `python backend/manage.py migrate` and `python backend/manage.py seed_model_config` finish without errors.
2. `pytest`, `pytest -m e2e` and `cd frontend && npm test` all pass.
3. With the server, worker and `npm run dev` running, the first run in docs/SETUP.md section 5 works with made-up text and a real OpenAI key. The **Usage** tab then shows a run with tokens.
4. Killing the worker mid-run (Ctrl+C twice, or `kill -9`) leaves the run *interrupted* about 11 minutes after its last update. A single Ctrl+C waits for the run to finish instead. After you start the worker again, **Resume** finishes the run.

## Changes after v1.0.0
- **Criterion 8 (task 14b):** the configurable interface now covers OpenAI, Anthropic (Claude), Google Gemini, Groq and any OpenAI-compatible platform, chosen per purpose in `ai_model_config`. Tests: `tests/test_model_providers.py`.

# Stage 2 acceptance check

Checked on 2026-12-07 against the Stage 2 parts of the SRS: 16.3 item 2 (PDF/DOCX export, orchestrator, architecture and database agents), so FR-004, FR-005, FR-006, FR-016, FR-019 and the design parts of FR-024, plus the Stage 2 added requirements in 16.4 (AR-01, AR-04, AR-09, AR-10). The Stage 1 added requirements were checked again for the new agents.

**Evidence:**
- **Backend:** 581 tests (`pytest`).
- **Frontend:** 63 tests (`cd frontend && npm test`).
- **Browser journeys:** two e2e tests (`pytest -m e2e`): `test_requirement_journey`, and `test_design_journey` (upload a Markdown SRS, analyse, approve, export the SRS as DOCX, run the design workflow, approve the architecture at its gate with both diagrams drawn by Mermaid, approve the database design, download the SQL script, check the approval history and activity log).

No test calls a real model.

## Functional requirements
| ID | Requirement | Status | Evidence |
|---|---|---|---|
| FR-004 | SRS documents: structured, by module, unique ids, versions, PDF and DOCX export, review and approval, history | Met | `requirements/srs.py`, `requirements/export.py`; test_srs_export.py (`test_approved_docx_is_the_frozen_srs_without_watermark`, `test_draft_exports_are_watermarked`, `test_approved_pdf`, `test_hostile_content_is_literal_text_and_nothing_is_fetched`); the SRS tab's download links; e2e DOCX download |
| FR-005 | Architecture: stack with reasons, high- and low-level design, components, integrations, infrastructure, component and data-flow diagrams, documentation | Met | `agents/architecture_agent`, `designs/checks.py`; `test_the_agent_saves_a_draft_design_and_waits_for_approval`, `test_architecture_checks`, `test_mermaid_rules`, `test_ids_are_kept_across_versions_and_never_reused`; the design page (frontend `design.test.tsx`); e2e journey. The design is a versioned document in the app; it has no file export (not in the Stage 2 task list). |
| FR-006 | Database: entities, tables, relationships, primary and foreign keys, ER diagram, SQL scripts, indexes and constraints, consistency review | Met | `agents/database_agent`, `designs/database_checks.py`, `designs/sql.py`; `test_the_consistency_review_goes_back_to_the_agent_once`, `test_foreign_keys_must_match`, `test_check_expressions`, `test_the_sql_script_is_valid_postgresql` (runs the script on PostgreSQL and rolls back), `test_sql_download`; e2e SQL download |
| FR-016 | Orchestrator: workflows, tasks to agents, order and dependencies, shared context, status, retries, failures, resume, approvals, execution log | Met | `workflows/`; test_workflows.py (`test_design_workflow_runs_to_the_end_through_both_gates`, `test_a_temporary_failure_is_retried_once`, `test_the_workflow_fails_after_max_attempts`, `test_a_permanent_failure_is_not_retried_and_resume_continues_the_same_run`, `test_cancel_stops_the_running_step`, `test_a_step_whose_worker_died_fails_the_workflow`); context via `context.build_for`; steps link to `agent_executions`; audit actions `workflow.*`; the Design tab's progress view |
| FR-019 | Project context: approved requirements, architecture decisions, standards, technology, history, shared between agents, no re-analysis of unchanged input, separated per project | Met for Stage 2 | `context/`; test_context.py (`test_build_for_never_crosses_projects`, `test_unchanged_input_reuses_the_earlier_result`, `test_reuse_never_crosses_projects`), `test_unchanged_input_reuses_the_design`. Source-code references need code, which arrives in Stage 3. |
| FR-024 | Approvals: requirement finalization, architecture approval, approval history | Met for Stage 2 | Owner-only approval of requirement versions and of both design kinds; workflow gates wait on them; `test_approval_records_it_writes_context_and_releases_the_gate`, `test_rejection_cancels_the_workflow`, `test_approval_history_lists_every_kind`; the approval history on the Design tab. Code changes, security exceptions, deployment, database migration and destructive operations belong to Stages 3 and 4 (the SQL script is never run). |

## Section 16.4, Stage 2 added requirements
| ID | Requirement | Status | Evidence |
|---|---|---|---|
| AR-01 | Keep an agent evaluation set and rerun it after prompt or model changes | Met for the requirement, architecture and database prompts | `agents/evals` and `run_agent_evals --agent requirement_analysis \| architecture_design \| database_design`: 10 requirement cases (task 14) and 5 cases each for prompts `architecture-design-v1` and `database-design-v1` (task 25), scored with the agents' own schema and code checks; test_agent_evals.py, test_agent_evals_registry.py (requirement scores unchanged), test_design_evals.py. Change-request runs are not evaluated (see Known limits). |
| AR-04 | A change request redoes only the affected work | Met | `designs/stale.py`, the `design_update` template; test_change_requests.py (`test_only_affected_sections_are_marked_stale`, `test_the_update_changes_only_stale_sections_in_a_new_draft`, `test_a_design_nothing_changed_for_is_carried_over_without_the_model`, `test_an_up_to_date_design_is_kept_and_its_gate_passes`); out-of-date markers in the UI |
| AR-09 | Accept PDF, DOCX and existing SRS files | Met | `requirements/files.py`; test_requirement_files.py (`test_pdf_text_is_extracted`, `test_docx_text_is_extracted_in_order_without_headers_and_footers`, `test_zip_bomb_is_rejected_before_parsing`, `test_docx_external_entities_are_never_resolved`); frontend `analysis.test.tsx`; e2e upload |
| AR-10 | Measurable targets for non-functional requirements | Met | Metric, target and unit on NFR items; `test_prompt_v2_asks_for_measurable_targets`, `test_nfr_without_a_target_is_retried_with_the_problem`, `test_nfr_without_a_target_can_be_saved_but_not_approved`; frontend `review.test.tsx` |

## Stage 1 added requirements, for the new agents
- **AR-02:** design output is validated by `ArchitectureOutput` and `DatabaseOutput` and by the code checks before it is saved, and again on every edit (`test_invalid_output_is_sent_back_once_with_the_problems`, `test_edits_are_validated`, `test_database_edits_are_checked`).
- **AR-05:** requirements, context, architecture and earlier designs are data blocks with their tags neutralised (`test_the_prompt_wraps_requirements_and_masked_context`); uploaded files are only extracted, never followed; Mermaid is restricted on save and drawn with `securityLevel: "strict"` as an image.
- **AR-06:** one output retry, the workflow's two attempts per step, the existing token and time limits per execution, cancel for workflows (`test_cancel_stops_the_running_step`).
- **AR-07:** every design records the prompt version (with `+design-update-v1` for change requests) and model of its execution.
- **AR-08:** the whole design-agent input is masked before the model call.

## Known limits (not Stage 2 defects)
- **Change-request runs (`design-update-v1`) are not evaluated** (AR-01). Check their output by hand after changing that prompt; a case per design agent is planned (docs/TASKS.md).
- **Design documents** are viewed in the app; there is no DOCX or PDF of an architecture or database design.
- **Design editing** is a JSON editor checked by the backend, not a form.
- **Checked by the project owner** with a real model and the real `.env` on 2026-12-07 (owner checklist below).

## Owner checklist (Stage 2)
Run these with your own `.env` and record the date here:
1. `python backend/manage.py migrate` finishes, and `pytest`, `pytest -m e2e` and `cd frontend && npm test` pass.
2. With the server, worker and `npm run dev` running, the "Design (Stage 2)" steps in docs/SETUP.md section 5 work with made-up requirements and a real model: both designs are produced, the diagrams are drawn, and the SQL script downloads.
3. Approving a changed requirements version marks the affected design sections out of date, and **Update designs** produces new drafts.

**Done by the owner on 2026-12-07.** Released as v2.0.0 the same day.

## Changes after the Stage 2 check, before v2.0.0
- **AR-01 (task 25):** evaluation cases for the architecture and database agents; the known gap is closed except for change-request runs (above).
- **Form errors:** errors clear when a field is edited or the tab changes, keep their space, and a reply from a program that isn't the API is named as such (rules in docs/TESTING.md).
- **Tests at release:** backend 623 (`pytest`), frontend 73 (`npm test`), two browser journeys (`pytest -m e2e`); no test calls a real model.
