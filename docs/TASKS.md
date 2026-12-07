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

Later: one change-request case per design agent, so the `design-update-v1` prompt is evaluated too (docs/ACCEPTANCE.md, Known limits). Planned in task 49.

# Stage 3 tasks: Build and test existing projects (SRS 16.5; AR-03, AR-11 to AR-13, AR-15 to AR-27)
Decisions (approved 2026-12-07):
- **Scope:** existing projects only (mode `test_existing`), from a GitHub URL or a local folder under `~/projects` (at most 500 MB and 50,000 files, copied in). `build_new` moves to a later stage; then the Coding Agent also generates new code.
- **Privacy:** project code goes to a cloud model only when the owner allows it for that project (default no). Model steps stop with a clear message until then. No local model endpoint in Stage 3.
- **Sandbox:** rootless Docker through the `docker` CLI (system requirement, no Python package). Installing dependencies may use the network without credentials, on a throwaway copy; builds, tests and scans run offline.
- **Tools, accepted in principle (confirm each in its task):** Docker images for Trivy (vulnerabilities, licences), Gitleaks (secrets) and Semgrep (our own small rule set, written or vendored by us); the language images each profile names. `cryptography` (task 32) and anything else need approval first.
- **Git:** GitHub only; push the branch only, after owner approval; fine-grained personal access token (selected repositories, contents write only, expires in 30 days or less), stored encrypted. Pull request creation is a small task after Stage 3.
- **Limits:** 3 fix attempts per defect, then a person decides; token budget per run and per project; "major change" thresholds per project (default 10 files or 300 changed lines).
- **Workspaces** are kept until the project is archived (the owner can delete one at any time); temporary run directories are removed after 7 days.
- **Code index:** PostgreSQL full-text search first; pgvector later.
- **Profiles:** Django + React first (this repository is one of its test repositories), Java Maven last.
- **Release:** Stage 3 ends with tag `v3.0.0` after its acceptance check.

- [x] 26. Stage 3 design docs: SRS v1.2 (16.5), Stage 3 sections of ARCHITECTURE, DATA_MODEL, SECURITY and API, and this task list (docs only)
- [x] 27. Generic approvals and gates: approval subjects beyond design versions (change set, push request, fix-limit decision), existing rows kept; gates find their subject generically; workflow start checks per template; project fields `mode` and the major-change thresholds. Built as a subject registry (`workflows/subjects.py`); the change-set, push and fix-limit subjects are registered, with their Approval columns, in tasks 44, 32 and 45
- [ ] 28. Shared foundations: masking moved to a shared module; time and step limits per agent; token budget per run and per project with a clear stop message (AR-26); model purposes `repo_analysis`, `qa`, `defect_analysis`, `coding` with the usual fallback; `skills` (names and versions) and `commit_sha` recorded on every execution (AR-07)
- [ ] 29. Docker sandbox (FR-022, AR-19): run a named profile command in a rootless container with fixed arguments (no shell), no network by default, CPU, memory, process and disk limits, read-only root, non-root user, empty environment, timeout, kill and clean-up, capped logs; a separate Celery queue; `FakeSandbox` for tests and opt-in `pytest -m sandbox`; SETUP.md for rootless Docker on Ubuntu 24.04 (AppArmor)
- [ ] 30. Workspaces (AR-15): connect a local folder (allowed root, limits, symlinks and special files refused, copied in) or a Git URL (task 31); one directory per project; delete by the owner; removed when the project is archived; temporary run directories cleaned after 7 days
- [ ] 31. Git (FR-021, AR-20): clone over https from GitHub with size and time limits, hooks and submodules off; platform branches only (`ai/...`), commit, diff; the safety rules in one module with tests (never the default or a protected branch, no force push, no history rewrite)
- [ ] 32. Git credentials and push: fine-grained token stored encrypted (key in `.env`; ask before adding `cryptography`), expiry recorded and warned about, used only for one Git command and never in URLs, `.git/config`, logs or prompts; push a branch behind an owner approval gate; audit entries; registers the push request (kind `push`) approval subject (task 27)
- [ ] 33. Stack profiles (AR-16, AR-18): TOML profile format (`tomllib`, no new dependency) with detection, images, install, build, test and lint commands, result parsers, pitfalls and a version; profile registry; discovery from build files, README and CI files in the sandbox; a person's command or image override per project
- [ ] 34. Django + React profile and result parsing: JUnit XML (pytest, Vitest) and linter output normalised into test results and findings; tested on small sample repositories and on this repository
- [ ] 35. Read-only baseline (AR-17): workflow step kind `system` (no model); `test_existing` workflow with the baseline only; install on a throwaway writable copy, then build, tests and lint offline; test runs and results saved; baseline report
- [ ] 36. Scans (AR-13, AR-23): Trivy (vulnerabilities, licences), Gitleaks (secrets), profile linters and our Semgrep rule set, in the sandbox; findings normalised and added to the baseline report
- [ ] 37. Review checkpoint (no code): the owner tries connect, baseline and scans on a real repository; findings recorded and the remaining tasks adjusted before work continues
- [ ] 38. Code privacy (AR-21): owner-only `code_to_cloud` setting (default no); code protection (excluded files, Gitleaks and pattern masking, masked files read-only, logs masked); one check before every model call that carries code; tests that a blocked project never reaches a provider
- [ ] 39. Tool layer and agent loop (AR-19): allowed tools (list, read, search, propose a patch, run a profile command by name) with permissions per agent, path confinement and step limits; `tool_calls` log; shared loop: schema-validated next action, tool, observation
- [ ] 40. Repository Analysis Agent (FR-009, read-only): structure, stack, baseline failures, risks and test gaps; analysis report; registered in the agent registry
- [ ] 41. QA Agent (FR-010): tests from approved requirements (if any) or from the code; adds test files only; runs them; test report
- [ ] 42. Defect Analysis Agent (FR-011): root cause, affected files and a fix plan from failed tests, logs and stack traces; defects and their history
- [ ] 43. Test protection (AR-11): code check on every diff (deleted or renamed test files, removed tests or assertions, new skip or xfail markers, loosened test configuration, lower coverage thresholds), with patterns from the profile
- [ ] 44. Coding Agent (FR-009, AR-27): fixes as patches on a platform branch, checked by task 43 and retested; gates for major changes, dependency, CI, build and configuration changes, migrations and destructive operations; a change to existing tests only as its own change set with a reason and its own gate; before/after comparison per attempt; registers the change set (kinds `code_change`, `test_change`, `migration`, `destructive`) approval subject (task 27)
- [ ] 45. Fix-loop limit (AR-22): at most 3 attempts per defect, then a fix-limit gate (accept, try again, stop); registers the fix-limit decision (kind `fix_limit`) approval subject (task 27)
- [ ] 46. Orchestrator loop and the full `test_existing` workflow: bounded repeating steps; baseline, scans, analysis, QA, then defect, fix and retest; push gate; final report
- [ ] 47. Reports and traceability (AR-03, AR-22): final run report (Markdown, DOCX and PDF with the existing export code); requirement codes linked to files, commits, tests and defects when the project has approved requirements
- [ ] 48. Code index (AR-24, FR-019): file and symbol chunks searched with PostgreSQL full-text search; source-code references in the project context; reindex on new commits
- [ ] 49. Evaluation cases (AR-01) for the Repository Analysis, QA, Defect Analysis and Coding Agents (sample repositories and recorded tool results, so scoring needs no Docker), plus one change-request case per design agent
- [ ] 50. Screens, part 1: connect a workspace, mode, stack override, privacy setting, token budget, thresholds, workflow progress, baseline, test results and findings
- [ ] 51. Screens, part 2: diffs, approval gates (change sets, test changes, push, fix limit), before/after and final reports
- [ ] 52. Java Maven profile and a small sample Maven project, to prove the agents are language-neutral (no agent code changes)
- [ ] 53. Stage 3 acceptance check: browser journey (connect a sample repository, baseline, fix, approve, report) with `FakeSandbox`, plus an opt-in real-Docker journey; check against SRS 16.5; update SETUP.md; then tag `v3.0.0`

Later (after Stage 3, stage to be decided): pull request creation on GitHub (small task); `build_new`, in two parts: a generated workspace from approved designs and a profile skeleton, then requirements implemented step by step with QA and the fix loop (the Coding Agent generates new code); pgvector embeddings for the code index.

