# Stage 1 tasks (one per session, commit after each)
- [x] 1. Project skeleton: Django, Ninja, PostgreSQL, settings from environment, pytest, health check
- [x] 2. Accounts: register, login, logout
- [x] 3. Projects and members, with access-control tests
- [x] 4. Model interface, fake provider, usage logging
- [x] 5. OpenAI client with retries and timeouts
- [x] 6. Requirement input, versions and items
- [x] 7. Requirement agent schema and LangGraph graph (fake provider), including masking of secrets and personal data before any model call (docs/SECURITY.md, AR-08)
- [x] 8. Celery and Redis, run status, cancel, resume
- [x] 9. Edit, approve, version history, SRS markdown
- [x] 10. React screens: login, projects, input, review, approve
- [x] 11. Playwright journey and audit logs
- [x] 12. Check against SRS section 13; write setup guide (docs/ACCEPTANCE.md, docs/SETUP.md)

# Stage 2 tasks: Design (SRS 16.3; AR-01, AR-04, AR-09, AR-10)
Decisions (approved 2026-12-04):
- **Orchestrator:** our own, with its state in PostgreSQL, run through the existing Celery task. Not one LangGraph graph per workflow.
- **Eval runs on the real model:** a manual command only, because they spend tokens.
- **Dependencies, accepted in principle:** `pypdf` and `python-docx` (16), `python-docx` and WeasyPrint for PDF (17), `mermaid` in the frontend (23). Confirm each in its task.
- **Out of scope:** Git, the Docker sandbox and coding agents (Stage 3), traceability beyond design (AR-03, Stage 3), and Ollama (Stage 5).

- [x] 13. Stage 2 design docs: ARCHITECTURE, DATA_MODEL and API for workflow runs and steps, approvals of every type, architecture and database documents, and project context; output schemas for the two new agents (docs only)
- [x] 14. Agent evaluation set (AR-01): made-up requirement texts with checks; `run_agent_evals` scores a prompt or model and saves the result with prompt and model version; fake provider in tests, real model run by hand
- [x] 14b. Model providers: OpenAI, Anthropic (Claude), Google Gemini, Groq and any OpenAI-compatible platform, chosen in ai_model_config; keys only in .env; evals can compare providers
- [x] 15. Measurable non-functional requirements (AR-10): metric, target and unit on NFR items; prompt v2, validation, edit fields, SRS output; existing NFRs flagged "needs a target"; re-run the evals
- [x] 16. File input (AR-09): upload PDF, DOCX, Markdown or text (including an existing SRS); extracted text becomes a requirement input; type and size limits; files are untrusted data (AR-05)
- [x] 17. SRS export (FR-004): DOCX and PDF of an approved version's frozen SRS; draft exports watermarked
- [x] 18. Project context (FR-019): approved requirements, architecture decisions, standards and technology choices per project; context assembled for each agent; input hashes so unchanged inputs are not analysed again; isolated per project
- [x] 19. Orchestrator (FR-016, FR-024): workflow runs and steps with dependencies on agent_executions and the agent registry; order, retries, resume, execution log; owner approval gates; approval history for all types (requirement approval moves onto it)
- [x] 20. Architecture Design Agent (FR-005): stack recommendations with reasons, high- and low-level architecture, components, integrations, infrastructure, component and data-flow diagrams (Mermaid); traced to requirement codes; versioned documents with review, edit and approval
- [x] 21. Database Design Agent (FR-006): entities, tables, keys, relationships, indexes, constraints, ER diagram (Mermaid), SQL scripts (generated, never run); code-based consistency check fed back to the agent once; versioned documents with review, edit and approval
- [x] 22. Change requests (AR-04): when a new requirement version is approved, mark only the affected design sections stale and re-run with just the changes; approved designs are never overwritten (a new draft instead)
- [x] 23. Screens: workflow progress and approval gates, architecture and database review, edit and approval with diagrams, stale markers, upload and export
- [x] 24. Stage 2 acceptance check: extend the browser journey (upload, then requirements, architecture, database and export), check against the Stage 2 parts of the SRS, update SETUP.md
- [x] 25. Design-agent evaluation cases (AR-01): 5 made-up cases each for the architecture and database agents; check types registered per agent (`eval_set.py`), so later agents add their own; requirement scores unchanged; `run_agent_evals --agent architecture_design | database_design`

Later (with the Stage 3 evaluation work): add one change-request case per design agent, so the `design-update-v1` prompt is evaluated too (docs/ACCEPTANCE.md, Known limits).
