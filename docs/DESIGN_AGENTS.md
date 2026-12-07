# Design agents (Stage 2)

The Architecture Design Agent (FR-005, task 20) and the Database Design Agent (FR-006, task 21). Both run as steps of the "design" workflow (docs/ARCHITECTURE.md, Orchestrator). Each saves a draft `design_versions` row (docs/DATA_MODEL.md).

## Shared rules
- **Inputs are data, never instructions (AR-05).** The approved requirements, the project context and any earlier design are sent inside `<requirements>`, `<context>` and `<design>` tags. Copies of those tags inside the data are removed, as in Stage 1.
- **Masking (AR-08).** Requirement content is already masked. Project context text is masked with `agents.requirement_agent.masking` before every model call.
- **One model call per attempt**, with the agent's Pydantic schema (AR-02). Invalid output goes back once with the problems, as in Stage 1: schema errors plus the code checks below. A second failure fails the run, and nothing is saved.
- **Limits (AR-06):** `AGENT_MAX_TOKENS_PER_RUN`, `AGENT_RUN_TIME_LIMIT_SECONDS`, `AI_MODEL_MAX_RETRIES`, and cancel and resume, all as in Stage 1.
- **Traceability.** Every component, integration, infrastructure item, entity and table lists the `requirement_codes` it serves. Every code must exist and be active in the approved requirement version. An active functional or non-functional requirement that nothing covers must appear in `uncovered_requirements` with a reason.
- **Stable ids.** The application, not the model, assigns ids to sections: CMP-001 (components), INT-001 (integrations), INF-001 (infrastructure), DEC-001 (decisions), ENT-001 (entities), TBL-001 (tables). As with requirement codes, ids are kept across versions and never reused.
- **Inferred choices are marked.** A choice the requirements don't state (such as a framework) is `source: inferred` and gives a reason. Technology fixed in the project context is followed, and is `source: context`.
- **Diagrams** are Mermaid text: `flowchart` for component and data-flow diagrams, `erDiagram` for the ER diagram. There's no HTML, no `click` callbacks and no `%%{init}` directives, and each diagram is at most 20,000 characters. The UI renders them with Mermaid's strict security level.
- **Recorded on every run (AR-07):** the prompt version (`architecture-design-v1`, `database-design-v1`), the model and the input hash.
- **Evaluation set (AR-01, task 25):** after changing a design prompt, schema, code check or model, run `python backend/manage.py run_agent_evals --agent architecture_design` (or `database_design`) and compare with the previous run. Cases and check types: `agents/evals/cases/<agent>/` and each agent's `eval_set.py` (docs/TESTING.md). Change-request runs (`design-update-v1`) are not evaluated yet.

## Architecture Design Agent
**Input:**
- the approved requirement version (overview, modules, active items with codes and acceptance criteria, NFR targets)
- project context (standards, technology choices, earlier decisions)
- for a change request (task 22): the current approved architecture and the changed requirement codes

**Steps:**
1. Check the input: the requirement version is approved, and there's at least one active item.
2. Assemble the context, then mask it.
3. Generate the architecture.
4. Validate: the schema, then the code checks.
5. Save a draft design version.

**Output schema (`ArchitectureOutput`):**
- `overview`: string, at most 5,000 characters
- `technology_stack`: [{`layer` (frontend | backend | database | infrastructure | integration | other), `choice`, `reason`, `alternatives`: [string], `source` (stated | inferred | context)}]
- `components`: [{`name`, `type` (frontend | backend | worker | database | external | other), `responsibility`, `interfaces`: [string], `requirement_codes`: [string]}]
- `integrations`: [{`name`, `purpose`, `direction` (inbound | outbound | both), `requirement_codes`}]
- `infrastructure`: [{`item`, `requirement`, `requirement_codes`}]
- `high_level`: string (the narrative of the whole design)
- `low_level`: [{`component` (a component name), `details`}]
- `diagrams`: [{`kind` (component | data_flow), `title`, `mermaid`}]; at least one of each kind
- `decisions`: [{`title`, `decision`, `reason`, `alternatives`: [string]}]
- `uncovered_requirements`: [{`code`, `reason`}]
- `open_questions`: [{`id`, `question`, `why_it_matters`}]

**Code checks:**
- names are unique
- `low_level` and the diagrams only name components that exist
- requirement codes are valid and active
- coverage, as above
- diagrams start with `flowchart` and contain no forbidden constructs

## Database Design Agent
**Input:**
- the approved requirement version and the approved architecture (stack and components)
- project context
- for a change request: the current approved database design and the changed codes

**Steps:** the same as the Architecture agent's, with database checks.

**Output schema (`DatabaseOutput`):**
- `overview`: string
- `entities`: [{`name`, `description`, `requirement_codes`}]
- `tables`: [{`name`, `entity`, `description`, `columns`, `primary_key`, `foreign_keys`, `indexes`, `checks`, `requirement_codes`}]
  - `columns`: [{`name`, `type`, `nullable`, `default`, `unique`, `description`}]
  - `primary_key`: [column]
  - `foreign_keys`: [{`columns`, `references_table`, `references_columns`, `on_delete` (cascade | restrict | set_null)}]
  - `indexes`: [{`columns`, `unique`}]
  - `checks`: [{`name`, `expression`}]
- `relationships`: [{`from_table`, `to_table`, `cardinality` (one_to_one | one_to_many | many_to_many), `description`}]
- `er_diagram`: Mermaid `erDiagram` text
- `uncovered_requirements`, `open_questions`: as for the architecture

**Column types** come from a fixed PostgreSQL list: bigint, integer, smallint, boolean, text, varchar(n), numeric(p,s), date, timestamptz, uuid, jsonb, bytea.

**Code checks (the FR-006 "consistency review"):**
- table and column names are valid lower_snake_case identifiers and not reserved words
- names are unique
- every table has a primary key
- every foreign key target table and column exists, with matching column counts and types
- index and check columns exist
- every entity has a table
- many-to-many relationships go through a junction table
- requirement codes are valid and covered
- check expressions use only the table's own columns, literals, comparisons, AND, OR, NOT, IN and IS NULL

**SQL script:**
- The **application** writes it from the validated `tables`, not the model, so it always matches the design and contains only checked names and types.
- It's a single PostgreSQL DDL file: CREATE TABLE, constraints and CREATE INDEX.
- It's offered for download (`GET /designs/{id}/sql`) and **never run** by the platform. Running migrations is Stage 3 or later, behind an FR-024 approval.

## Implementation notes (task 20)
- Ids: an item of agent output named like an item of the previous design of that kind (case and spacing ignored) keeps its id; anything else gets the next number after the highest ever used in the project, so ids are never reused. An edit keeps the ids it sends, which must belong to the version being edited.
- Diagram names: in `component` diagrams every node label must be the name of a component or an integration; `data_flow` diagrams may also show people and outside actors. Lines starting with `subgraph`, `style`, `classDef`, `click` and similar are not read as nodes (`click` is rejected anyway).
- Input hash: sha256 of the masked prompt text, the prompt version and the model. A succeeded run of the same agent in the same project with the same hash is reused (its design version), unless the workflow step runs fresh (after a rejection).
- Approving an architecture writes its technology stack and decisions to the project context as `architecture_decision` entries, replacing those of the architecture approved before it.

## Implementation notes (task 21)
- The database agent's input: the approved requirement version, the approved architecture (overview, stack, components with their codes, decision titles; from the workflow's architecture step, or the latest approved one), and the project context.
- Further checks: column defaults are only a literal, `now()`, `current_date`, `current_timestamp` or `gen_random_uuid()`; a foreign key must reference the target's primary key or a unique column or index; `on_delete: set_null` needs nullable columns; two indexes on the same columns are refused; check expressions may not call functions. Names are checked against PostgreSQL's reserved words (such as `user`, `order`, `group`).
- The SQL script: `BEGIN;`, one `CREATE TABLE` per table (columns, `NOT NULL`, `DEFAULT`, `UNIQUE`, the primary key and checks), then every foreign key as `ALTER TABLE ... ADD CONSTRAINT` (so table order does not matter), then indexes, `COMMIT;`. Constraint names longer than 63 characters are shortened with a hash. A test runs the script on PostgreSQL in a throwaway schema and rolls back.

## Behaviour on change requests (task 22)
- The agent gets the current approved design, the stale section ids and the changed requirement codes.
- It returns a full design. Sections not marked stale must come back unchanged (same ids and content), and code checks reject any other change.
- The result is a new draft based on the approved design. The approved design is never changed.
- Built in task 22: see docs/ARCHITECTURE.md (Change requests). A `document` entry with scope `all` (the architecture changed) lets any part of a database design change.
