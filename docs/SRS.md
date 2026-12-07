# SOFTWARE REQUIREMENTS SPECIFICATION (SRS)
# AI SOFTWARE DEVELOPMENT PLATFORM
### Version 1.2 (draft)

---

# 1. Project Overview

## 1.1 Project Name
AI Software Development Platform

## 1.2 Project Purpose

The purpose of this project is to develop a reusable, intelligent, multi-agent AI Software Development Platform that automates the complete software development lifecycle.

The platform should allow users to provide software requirements as input. Based on those requirements, the system should automatically analyze, plan, design, develop, test, review, and prepare software for deployment.

The platform should use multiple specialized AI agents working together under a central Orchestrator Agent.

It should support multiple programming languages, frameworks, databases, and deployment environments without requiring a separate AI infrastructure for each project.

## 1.3 Main Objective

Develop a common AI infrastructure that can:

1. Understand user-provided software requirements.
2. Analyze and convert requirements into structured SRS documentation.
3. Generate software architecture and technical designs.
4. Design database structures and API specifications.
5. Generate frontend and backend source code.
6. Generate and execute automated test cases.
7. Identify and resolve software defects.
8. Perform code quality and security analysis.
9. Prepare deployment configurations.
10. Deploy approved applications to the target server.
11. Maintain project history, generated files, and execution records.
12. Support reusable agents, skills, tools, and workflows for future projects.

---

# 2. Project Scope

The platform must provide a common infrastructure for automating software development activities.

## 2.1 In Scope

- AI-powered requirement analysis.
- Automatic SRS generation.
- Software architecture generation.
- Database design.
- API specification generation.
- Frontend development automation.
- Backend development automation.
- Source code generation and modification.
- Code review and quality analysis.
- Test case generation.
- Test automation and execution.
- Defect identification and correction.
- Security and vulnerability analysis.
- Deployment preparation and automation.
- Git integration and version management.
- Project documentation generation.
- AI model integration.
- Multiple AI agent coordination.
- Reusable skills and tools.
- Project execution monitoring.
- Human approval and review workflows.

## 2.2 Out of Scope for Initial Version

The following capabilities are not mandatory in the first release:

- Fully autonomous production deployment without approval.
- Training a custom foundation AI model.
- Building proprietary GPU infrastructure.
- Supporting every programming language immediately.
- Unrestricted execution of generated code.
- Automatic production database modifications without approval.

These can be introduced in subsequent versions.

---

# 3. Overall System Architecture

The platform should follow a modular, multi-agent architecture.

## 3.1 Architecture Components

### A. User Interface Layer

Provides the interface through which users interact with the platform.

Responsibilities:

- Create projects.
- Enter software requirements.
- Select technologies.
- Configure AI models.
- Monitor agent activities.
- View generated documentation.
- Review generated source code.
- View test execution reports.
- Approve or reject proposed changes.
- Monitor deployment status.

### B. API and Backend Layer

Responsible for:

- User authentication.
- Project management.
- Requirement management.
- Agent configuration.
- Workflow management.
- AI model communication.
- Database operations.
- Execution history.
- Reporting.

### C. AI Orchestrator Layer

The Orchestrator Agent is the central component.

Responsibilities:

- Understand user requests.
- Break requirements into smaller tasks.
- Prepare execution plans.
- Identify required agents.
- Assign tasks to appropriate agents.
- Manage task dependencies.
- Exchange information between agents.
- Monitor agent execution.
- Handle failures and retries.
- Request human approval when required.
- Maintain workflow state.

### D. Specialized AI Agent Layer

The platform should support multiple specialized agents.

1. Requirement Analysis Agent.
2. Architecture Design Agent.
3. Database Design Agent.
4. Frontend Development Agent.
5. Backend Development Agent.
6. Coding Agent.
7. QA Automation Agent.
8. Code Review Agent.
9. Security Analysis Agent.
10. DevOps and Deployment Agent.
11. Documentation Agent.

Each agent must have independent instructions, responsibilities, tools, input/output definitions, and execution history.

### E. AI Model Layer

The platform must support both cloud-based and local AI models.

- OpenAI API.
- Ollama local models.

A common model integration interface should allow additional AI providers to be integrated later.

### F. Infrastructure Layer

Responsible for:

- PostgreSQL database.
- Redis and background processing.
- Git repositories.
- Docker-based execution.
- File management.
- Logging and monitoring.
- Deployment infrastructure.

---

# 4. Functional Requirements

## FR-001: User Management

The system shall provide user authentication and authorization.

Features:

- User registration.
- Login and logout.
- Role-based access.
- User permissions.
- Project access management.
- Activity history.

## FR-002: Project Management

The system shall allow users to create and manage multiple software projects.

Features:

- Create projects.
- Edit project details.
- Archive projects.
- Delete projects with appropriate authorization.
- Configure project technologies.
- Configure project environments.
- View project progress.
- Maintain project history.
- Resume previously interrupted projects.

Each project must maintain independent requirements, architecture, source code references, agent executions, and test results.

## FR-003: Requirement Analysis Agent

This is the first module to be developed.

The system shall accept natural-language software requirements and analyze them automatically.

Features:

- Accept text-based requirements.
- Identify functional requirements.
- Identify non-functional requirements.
- Identify software modules.
- Identify business rules.
- Identify dependencies.
- Identify assumptions.
- Identify missing information.
- Generate clarification questions.
- Generate acceptance criteria.
- Identify technical constraints.
- Generate structured SRS documentation.
- Allow users to review and modify generated requirements.
- Maintain requirement versions.

Output:

- Project overview.
- Functional requirements.
- Non-functional requirements.
- Business rules.
- Module specifications.
- Technical requirements.
- Dependencies.
- Assumptions.
- Clarification questions.
- Acceptance criteria.

## FR-004: SRS Document Generation

The system shall automatically generate professional software requirement documents.

Features:

- Generate structured SRS documents.
- Organize requirements by modules.
- Assign unique requirement IDs.
- Maintain requirement versions.
- Export documents into PDF and DOCX.
- Allow users to review and approve documents.
- Maintain document history.

## FR-005: Architecture Design Agent

The system shall analyze approved requirements and generate software architecture.

Features:

- Recommend technology stacks.
- Generate high-level architecture.
- Generate low-level architecture.
- Identify frontend and backend components.
- Identify integrations.
- Identify infrastructure requirements.
- Generate component diagrams.
- Generate data-flow diagrams.
- Generate technical design documentation.

## FR-006: Database Design Agent

The system shall generate database designs based on approved requirements.

Features:

- Identify database entities.
- Generate table structures.
- Identify relationships.
- Recommend primary and foreign keys.
- Generate ER diagrams.
- Generate SQL scripts.
- Identify indexes and constraints.
- Review database design consistency.

## FR-007: Frontend Development Agent

The system shall generate frontend source code based on approved requirements and architecture.

Features:

- Generate project structure.
- Generate UI components.
- Generate pages and forms.
- Generate frontend validation.
- Integrate backend APIs.
- Follow project-specific coding standards.
- Modify existing frontend code.
- Generate frontend documentation.

## FR-008: Backend Development Agent

The system shall generate backend applications and APIs.

Features:

- Generate backend project structure.
- Generate models and database operations.
- Generate API endpoints.
- Generate business logic.
- Generate authentication and authorization.
- Generate input validation.
- Implement error handling.
- Integrate external services.
- Modify existing backend code.

## FR-009: Coding Agent

The system shall provide an AI coding agent capable of creating, analyzing, modifying, and debugging source code.

Features:

- Generate source code.
- Analyze existing repositories.
- Understand project structure.
- Identify code dependencies.
- Modify existing files.
- Identify defects.
- Suggest fixes.
- Apply approved fixes.
- Maintain code change history.
- Generate code documentation.

## FR-010: QA Automation Agent

The system shall automatically generate and execute software test cases.

Features:

- Analyze approved requirements.
- Generate functional test cases.
- Generate positive test cases.
- Generate negative test cases.
- Generate boundary test cases.
- Generate API test cases.
- Generate UI automation test cases.
- Generate regression test cases.
- Execute automated tests.
- Capture execution results.
- Generate test reports.
- Identify failed test cases.

Supported technologies should initially include:

- Pytest.
- Playwright.

Additional automation frameworks can be integrated later.

## FR-011: Defect Analysis Agent

The system shall analyze software defects and suggest corrections.

Features:

- Analyze application errors.
- Analyze logs and stack traces.
- Identify potential root causes.
- Identify affected modules.
- Suggest code corrections.
- Generate regression tests.
- Verify proposed fixes.
- Maintain defect history.

## FR-012: Code Review Agent

The system shall review generated and existing source code.

Features:

- Coding-standard validation.
- Code quality analysis.
- Duplicate code identification.
- Performance review.
- Error-handling review.
- Dependency review.
- Maintainability analysis.
- Generate review reports.

## FR-013: Security Analysis Agent

The system shall analyze application security.

Features:

- Identify insecure coding practices.
- Check dependency vulnerabilities.
- Identify exposed credentials.
- Analyze authentication and authorization.
- Review API security.
- Identify common application vulnerabilities.
- Generate security reports.
- Recommend corrective actions.

## FR-014: DevOps and Deployment Agent

The system shall prepare and manage application deployment activities.

Features:

- Generate Docker configurations.
- Generate deployment scripts.
- Configure application environments.
- Integrate with Git.
- Prepare server configuration.
- Deploy applications to approved environments.
- Execute deployment verification.
- Maintain deployment history.
- Support rollback to previous versions.

Production deployment must require explicit user approval.

## FR-015: Documentation Agent

The system shall automatically generate project documentation.

Features:

- Technical documentation.
- API documentation.
- Installation documentation.
- Deployment documentation.
- User documentation.
- Developer documentation.
- Release notes.
- Change history.

## FR-016: AI Orchestrator

The system shall coordinate all specialized agents.

Features:

- Create execution workflows.
- Assign tasks to agents.
- Manage execution order.
- Manage dependencies.
- Share project context.
- Track task status.
- Retry failed tasks.
- Handle agent failures.
- Resume interrupted workflows.
- Request user approval.
- Maintain execution logs.

## FR-017: AI Model Management

The system shall support multiple AI providers.

Initial providers:

1. OpenAI API.
2. Ollama.

Features:

- Configure AI providers.
- Configure model names.
- Select models for individual agents.
- Route tasks based on complexity.
- Support model fallback.
- Track API usage.
- Track token consumption.
- Track model execution time.
- Monitor AI costs.
- Support future AI providers.

The AI model integration must be independent of individual agent implementations.

## FR-018: Model Router

The platform shall automatically select an appropriate AI model based on:

- Task complexity.
- Model availability.
- Cost.
- Performance.
- Privacy requirements.
- Model capabilities.

Example routing:

| Task | Preferred model |
|---|---|
| Complex requirement analysis | OpenAI |
| Architecture planning | OpenAI |
| Simple documentation | Ollama |
| Basic code analysis | Ollama |
| Complex debugging | OpenAI |
| Test-case generation | Ollama |
| Security analysis | OpenAI |

The model selection must be configurable.

## FR-019: Project Memory and Context Management

The system shall maintain project-specific context.

Features:

- Store approved requirements.
- Store architecture decisions.
- Store coding standards.
- Store technology configurations.
- Store project documentation.
- Retrieve relevant source-code references.
- Maintain project history.
- Share relevant context between agents.
- Avoid repeatedly analyzing unchanged information.

Project context must remain separated between projects.

## FR-020: Reusable Skills and Tools

The system shall support reusable AI skills and tools.

Features:

- Create reusable skills.
- Update existing skills.
- Assign skills to agents.
- Reuse coding instructions.
- Reuse testing instructions.
- Reuse deployment instructions.
- Maintain skill versions.
- Manage tool permissions.
- Share approved skills across projects.

## FR-021: Git Integration

The system shall integrate with Git-based source control.

Features:

- Create repositories.
- Clone repositories.
- Create branches.
- Commit changes.
- Track modified files.
- Review code differences.
- Maintain commit history.
- Support rollback.
- Integrate with GitHub or other supported Git providers.

## FR-022: Code Execution Environment

The system shall provide isolated execution environments for generated code.

Features:

- Create separate project workspaces.
- Execute code in Docker containers.
- Restrict filesystem access.
- Restrict network access where appropriate.
- Apply CPU and memory limits.
- Capture execution logs.
- Terminate failed processes.
- Clean up temporary environments.

Agents must not receive unrestricted access to the host operating system.

## FR-023: Monitoring and Reporting

The system shall provide centralized monitoring.

Features:

- Project progress.
- Agent execution status.
- Task completion status.
- Failed task information.
- AI model usage.
- Token consumption.
- Execution duration.
- Test results.
- Security reports.
- Deployment status.
- Error logs.

## FR-024: Human Approval and Control

The system shall provide human approval workflows.

Approval must be supported for:

- Requirement finalization.
- Architecture approval.
- Major code modifications.
- Security exceptions.
- Production deployment.
- Database migration.
- Destructive operations.

The system shall maintain approval history.

---

# 5. Non-Functional Requirements

## NFR-001: Scalability

The architecture must support adding new agents, tools, projects, programming languages, and AI models without redesigning the entire platform.

## NFR-002: Modularity

Each agent must operate as an independent module with defined interfaces.

## NFR-003: Reusability

Common infrastructure must be reusable across different software development projects.

## NFR-004: Performance

The system should support parallel execution of independent tasks.

Long-running AI operations should execute asynchronously.

## NFR-005: Reliability

The system must support:

- Retry mechanisms.
- Failure recovery.
- Workflow checkpoints.
- Execution history.
- Error logging.
- Interrupted workflow recovery.

## NFR-006: Security

The platform must provide:

- Secure authentication.
- Role-based permissions.
- Encrypted secrets.
- Secure API communication.
- Isolated code execution.
- Audit logs.
- Restricted agent permissions.

## NFR-007: Maintainability

The application must use a modular architecture, reusable services, standardized interfaces, and centralized configuration.

## NFR-008: Portability

The platform should initially run on Ubuntu and support containerized deployment.

Future support for other operating systems should be possible.

## NFR-009: Extensibility

New AI models, agents, tools, frameworks, and deployment providers must be integrable without changing existing agent implementations unnecessarily.

## NFR-010: Observability

The system must provide logs, metrics, execution traces, and failure reports.

---

# 6. Technology Stack

The initial technology selection is as follows.

| Component | Technology |
|---|---|
| Operating System | Ubuntu Linux |
| Programming Language | Python |
| Backend Framework | Django |
| API Framework | Django Ninja |
| Frontend | React + TypeScript |
| Agent Orchestration | LangGraph |
| Cloud AI | OpenAI API |
| Local AI | Ollama |
| Database | PostgreSQL |
| Vector Database | pgvector |
| Task Queue | Celery |
| Message Broker | Redis |
| Code Management | Git |
| Code Execution | Docker |
| API Testing | Pytest |
| UI Automation | Playwright |
| Deployment | AWS |
| Monitoring | Prometheus + Grafana |

The technology stack should be configurable rather than hardcoded into the agent architecture.

---

# 7. System Architecture and Folder Structure

The system should follow a modular structure.

```text
ai_software_platform/
│
├── backend/
│   ├── config/
│   ├── projects/
│   ├── requirements/
│   ├── agents/
│   │   ├── orchestrator/
│   │   ├── requirement_agent/
│   │   ├── architecture_agent/
│   │   ├── database_agent/
│   │   ├── frontend_agent/
│   │   ├── backend_agent/
│   │   ├── coding_agent/
│   │   ├── qa_agent/
│   │   ├── defect_agent/
│   │   ├── security_agent/
│   │   ├── devops_agent/
│   │   └── documentation_agent/
│   │
│   ├── ai_models/
│   │   ├── openai_client.py
│   │   ├── ollama_client.py
│   │   ├── model_router.py
│   │   └── model_config.py
│   │
│   ├── workflows/
│   ├── skills/
│   ├── tools/
│   ├── services/
│   ├── database/
│   └── common/
│
├── frontend/
│   ├── dashboard/
│   ├── projects/
│   ├── agents/
│   ├── reports/
│   └── settings/
│
├── generated_projects/
│
├── docker/
│
├── tests/
│
├── documentation/
│
├── scripts/
│
├── docker-compose.yml
├── requirements.txt
├── .env
└── README.md
```

---

# 8. Database Requirements

The platform should use PostgreSQL as its primary database.

Initial database entities:

| Table | Purpose |
|---|---|
| users | User information |
| roles | User roles |
| projects | Project information |
| project_requirements | Original requirements |
| requirement_versions | Requirement history |
| srs_documents | Generated SRS documents |
| agents | Agent configurations |
| agent_tasks | Assigned tasks |
| agent_executions | Execution history |
| ai_model_config | Model configuration |
| ai_model_usage | AI consumption and cost |
| project_context | Project memory |
| skills | Reusable agent skills |
| tools | Available agent tools |
| generated_files | Generated file references |
| test_cases | Generated test cases |
| test_results | Test execution results |
| code_reviews | Code review results |
| security_reports | Security analysis |
| approvals | Approval history |
| deployments | Deployment history |
| audit_logs | System activity |

The database must support project-level data separation, execution tracking, and historical records.

---

# 9. End-to-End System Workflow

The expected workflow is:

1. User creates a project.
2. User enters software requirements.
3. Requirement Agent analyzes the input.
4. System identifies missing information.
5. User reviews and approves requirements.
6. Architecture Agent generates technical architecture.
7. Database Agent prepares database design.
8. Frontend and Backend Agents generate application code.
9. Coding Agent performs code analysis and modifications.
10. QA Agent generates and executes test cases.
11. Defect Agent analyzes failed tests.
12. Coding Agent applies approved corrections.
13. Security Agent reviews the application.
14. Code Review Agent validates code quality.
15. DevOps Agent prepares deployment.
16. User approves production deployment.
17. System deploys the application.
18. System verifies deployment.
19. Documentation Agent generates final documentation.
20. Platform stores execution history and project artifacts.

The workflow must support conditional execution, retries, approvals, and resuming interrupted operations.

---

# 10. Initial Development Phases

The project should be implemented incrementally.

| Phase | Module | Deliverable |
|---|---|---|
| Phase 1 | Requirement Analysis Agent | Requirement analysis and structured SRS |
| Phase 2 | SRS Generator | PDF and DOCX documentation |
| Phase 3 | Architecture Agent | Software architecture and diagrams |
| Phase 4 | Orchestrator Agent | Multi-agent coordination |
| Phase 5 | Coding Agent | Source-code generation and modification |
| Phase 6 | QA Agent | Test generation and execution |
| Phase 7 | Security Agent | Security analysis and reports |
| Phase 8 | DevOps Agent | Deployment automation |
| Phase 9 | Dashboard | Centralized platform interface |
| Phase 10 | Ollama Integration | Local AI model support and hybrid routing |

The first implementation must focus on the Requirement Analysis Agent.

---

# 11. Infrastructure and Installation Requirements

## Initial Environment

- Operating system: Ubuntu.
- Python development environment.
- PostgreSQL database.
- Git.
- Django and Django Ninja.
- OpenAI API integration.
- LangGraph.
- Docker (for subsequent code execution phase).

## AI Infrastructure

The platform must support two AI execution modes:

**Cloud mode:**
- OpenAI API.
- API-based model configuration.
- Usage and cost tracking.

**Local mode:**
- Ollama.
- Local model execution.
- Local API integration.

**Hybrid mode:**
- Task-based model selection.
- Cloud/local model routing.
- Configurable fallback.
- Cost optimization.

Initially, OpenAI API will be used because dedicated local AI hardware is not available.

Ollama integration must remain part of the architecture for future implementation.

---

# 13. Acceptance Criteria

The platform will be considered ready for its initial release when:

1. Users can create and manage projects.
2. Users can submit software requirements.
3. The Requirement Agent can analyze requirements.
4. The system can generate structured SRS documentation.
5. Generated requirements can be reviewed and modified.
6. Requirement versions can be maintained.
7. Analysis results can be saved in PostgreSQL.
8. OpenAI integration works through a configurable interface.
9. AI usage and execution history can be recorded.
10. The system handles API failures gracefully.
11. The application can run on Ubuntu.
12. The architecture supports adding further specialized agents.
13. The AI model integration supports future Ollama connectivity.
14. Project data is isolated.
15. The system can resume previously saved project work.

---

# 14. Future Enhancements

The following improvements can be considered after the initial platform is stable:

- Additional AI model providers.
- Advanced project memory using vector search.
- Automatic technology-stack selection.
- Multi-language source-code generation.
- Advanced parallel agent execution.
- Automatic code optimization.
- Continuous integration and delivery.
- Advanced performance testing.
- Automated vulnerability remediation.
- Multi-server deployment.
- Cost-based AI model optimization.
- Reusable industry-specific development skills.
- Autonomous software development workflows.

---

# 15. Final Project Objective

The ultimate objective is to build a reusable AI Software Development Platform that minimizes manual software development activities.

Users should be able to provide requirements without manually managing every development stage.

The platform should intelligently coordinate specialized AI agents to analyze requirements, design architecture, generate source code, test applications, identify defects, perform security reviews, and prepare deployment.

The same infrastructure should be reusable for future software projects regardless of their programming language, framework, or application type.

**Core principle: Build the common AI development infrastructure once and reuse it across multiple software projects.**

---

# 16. Version 1.1 Amendments

Where this section differs from earlier sections, this section applies.

## 16.1 Corrections
- The agent list in 3.1.D includes the Defect Analysis Agent (FR-011).
- Frontend and Backend Agents create new code. The Coding Agent changes and fixes existing code.
- Section 13 is the acceptance criteria for the MVP (Stage 1) only.
- A basic web UI is part of Stage 1.
- Fixes made after testing, security or code review are retested. After 3 failed attempts (proposed limit), a person decides.
- All approval types in FR-024 are workflow gates.
- Privacy rules override preferred-model routing. Until Ollama is available, tasks use a configured fallback, and data that may not leave the machine is not sent.
- Additional tables: see DATA_MODEL.md.
- `.env` is never committed.

## 16.2 Added requirements
| ID | Requirement |
|---|---|
| AR-01 | Keep an agent evaluation set and rerun it after prompt or model changes. |
| AR-02 | Every agent returns schema-validated structured output. |
| AR-03 | Trace each requirement to design, code, tests and defects. |
| AR-04 | A change request redoes only the affected work. |
| AR-05 | Treat uploaded files, repositories and logs as untrusted data, never as instructions. |
| AR-06 | Limit steps, retries, tokens and run time; users can cancel a run. |
| AR-07 | Record prompt, model and skill version for every output. |
| AR-08 | Define what data may go to cloud models; mask secrets and personal data. |
| AR-09 | Accept PDF, DOCX and existing SRS files as input. |
| AR-10 | Give non-functional requirements measurable targets. |
| AR-11 | Agents must not weaken or delete tests to make them pass. |
| AR-12 | Each agent gets only short-lived, task-specific access. |
| AR-13 | Check that generated dependencies exist, are safe and are licensed for use. |
| AR-14 | The reviewer agent judges code without the coding agent's reasoning. |

## 16.3 Build stages (replace section 10)
1. MVP: login, projects, model interface, Requirement Agent, review screen, versions, logs.
2. Design: PDF/DOCX export, orchestrator, architecture and database agents.
3. Build and test: Docker sandbox first, then Git, coding agents, QA and defect loop.
4. Release: security, code review, deployment, rollback, documentation.
5. Expand: Ollama routing, richer dashboard, more languages.

## 16.4 Stage placement of added requirements
Stage 1: AR-02, AR-05, AR-06, AR-07, AR-08. Stage 2: AR-01, AR-04, AR-09, AR-10. Stage 3: AR-03, AR-11, AR-12, AR-13. Stage 4: AR-14.

# 16.5 Version 1.2 Amendments (Stage 3: build and test existing projects)

Where this section differs from earlier sections, including 16.1 to 16.4, this section applies.

## 16.5.1 Corrections
- Stage 3 covers **existing projects**: the platform connects a project's code by Git URL (GitHub) or from a local folder, records a read-only baseline, then analyses, tests and fixes it, and ends every run with a final report.
- Building **new** projects from approved designs (the `build_new` mode) moves out of Stage 3 to a later stage. When it is built, the Coding Agent also generates new code; this replaces the 16.1 statement that only the Frontend and Backend Agents create new code.
- Agents are **language-neutral**. Knowledge of a language or framework (Docker images, build, test and lint commands, how to read results, known pitfalls) lives in versioned **stack profiles**, which are data, not agent code. Stage 3 ships a Django + React profile and, last, a Java (Maven) profile to prove the agents are language-neutral.
- Without a local model (Ollama is Stage 5), **project code reaches a cloud model only when the project allows it** (AR-21, default no). Steps that need a model stop with a clear message until the owner allows it; steps without a model (baseline, scans, test protection, reports) still run.
- The **3-attempt limit** in 16.1 applies per defect; a run also has a token budget (AR-26).
- **FR-021:** Stage 3 clones, branches, commits, shows differences and pushes branches (after approval) to GitHub. Creating repositories and pull requests is not in Stage 3; pull request creation is a small task after Stage 3.
- **FR-022** is met with rootless Docker on the machine that runs the platform.
- **Stage 5** adds a local runner (a helper that executes on the user's machine), more stack profiles and Ollama.

## 16.5.2 Added requirements
| ID | Requirement |
|---|---|
| AR-15 | A project can have a workspace: an existing repository from a GitHub URL or a local folder (copied in, never changed in place). A project's mode is `test_existing` in Stage 3 (`build_new` later). Workspaces are isolated per project and kept until the project is archived or the owner deletes them. |
| AR-16 | Agents are language-neutral. Docker images, install, build, test and lint commands, result parsing and known pitfalls come from versioned stack profiles. |
| AR-17 | Before any change, a read-only baseline (install, build, tests, lint, scans) is recorded; every later result is compared with it. Installing dependencies happens on a throwaway copy, so the workspace stays clean. |
| AR-18 | For a stack without a profile, the platform detects build files and tries commands found in README and CI files, inside the sandbox. A person can supply a build or test command or a Docker image instead. |
| AR-19 | Agents act only through allowed tools, never a free shell, in a sandbox with no access to the host, no network (except installing dependencies, without credentials), CPU, memory, process and disk limits and timeouts. Refines AR-12 and FR-022. |
| AR-20 | Git rules are enforced in code: work only on platform branches, never the default or a protected branch, no force push or history rewrite, and pushing needs owner approval. Git credentials are scoped and expiring (a fine-grained token for selected repositories, contents write only, at most 30 days), stored encrypted, and never shown to a model, log or prompt. |
| AR-21 | Each project has a setting "may source code go to cloud models?", default no, changed only by the owner. Before any model call, code-specific protection applies: excluded files, secret scanning, and files with masked values are read-only for agents. |
| AR-22 | Every fix is retested. After 3 failed attempts on a defect a person decides. Each run produces a before/after comparison and a final report. |
| AR-23 | Source code is checked with the stack profile's linters and a small rule set (Semgrep) maintained in this repository; findings are in the report. Dependencies, vulnerabilities and licences are checked under AR-13, and secrets with a secret scanner. |
| AR-24 | Repositories are indexed (full-text search first) so agents get relevant source-code references, as FR-019 requires. |
| AR-25 | Automated tests are deterministic: the fake model provider, no real network, and Docker only in opt-in integration tests. |
| AR-26 | Model use has a token budget per run and per project; reaching it stops the run with a clear message. |
| AR-27 | A change that is large (thresholds per project, default more than 10 files or 300 changed lines), touches dependencies, CI, build or configuration files, adds a database migration or is destructive needs owner approval before it is kept. A change to existing tests is never part of a fix: it is proposed as its own change with its own reason and approval. |

## 16.5.3 Build stages and placement (replaces the Stage 3 line of 16.3 and 16.4)
- **Stage 3, build and test existing projects:** Docker sandbox and tools, workspaces and Git, stack profiles, read-only baseline and scans, Repository Analysis, QA, Defect Analysis and Coding Agents, fix loop, reports, code index, evaluation cases, screens.
- **Stage 3 requirements:** AR-03 (requirements to code, tests and defects, when the project has approved requirements), AR-11, AR-12, AR-13, AR-15 to AR-27.
- **Later stage:** `build_new` (new projects from approved designs).
- **Stage 5 adds:** the local runner, more stack profiles, Ollama.

