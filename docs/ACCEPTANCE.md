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
