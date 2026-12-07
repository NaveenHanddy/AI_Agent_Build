// Shapes from docs/API.md.

export type Role = "owner" | "editor" | "viewer";

export interface User {
  id: number;
  username: string;
  email: string;
}

export interface UserRef {
  id: number;
  username: string;
}

export interface Project {
  id: number;
  name: string;
  description: string;
  status: "active" | "archived";
  owner: UserRef;
  role: Role;
  mode: "test_existing";
  major_change_files: number;
  major_change_lines: number;
  created_at: string;
  updated_at: string;
}

export interface Member {
  user: UserRef;
  role: Role;
  created_at: string;
}

export interface RequirementInput {
  id: number;
  project_id: number;
  text: string;
  created_by: UserRef;
  created_at: string;
}

/** An uploaded requirement file (task 16); its text was saved as requirement input `requirement_id`. */
export interface RequirementFile {
  id: number;
  project_id: number;
  name: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  characters: number;
  requirement_id: number;
  uploaded_by: UserRef;
  created_at: string;
}

export type ItemType = "functional" | "non_functional" | "business_rule" | "technical";

export interface Item {
  code: string;
  type: ItemType;
  module: string;
  title: string;
  description: string;
  priority: "must" | "should" | "could";
  source: "stated" | "inferred";
  status: "active" | "removed";
  acceptance_criteria: string[];
  /** Measurable target of a non-functional requirement; empty for other types. */
  metric: string;
  target: string;
  unit: string;
}

/** An item as sent in an edit: new items have no code yet. */
export type ItemInput = Omit<Item, "code"> & { code?: string };

export interface ClarificationQuestion {
  id: string;
  question: string;
  why_it_matters: string;
}

export interface VersionContent {
  overview: string;
  modules: { name: string; description: string }[];
  dependencies: string[];
  assumptions: string[];
  clarification_questions: ClarificationQuestion[];
}

export interface Approval {
  user: UserRef;
  decision: string;
  comment: string;
  created_at: string;
}

export interface Changes {
  based_on_number: number;
  added: string[];
  removed: string[];
  changed: string[];
}

export interface VersionSummary {
  id: number;
  project_id: number;
  number: number;
  status: "draft" | "approved";
  source_input_id: number;
  based_on_id: number | null;
  approval: Approval | null;
  item_count: number;
  created_by: UserRef;
  created_at: string;
  updated_at: string;
}

export interface Version extends Omit<VersionSummary, "item_count"> {
  content: VersionContent;
  items: Item[];
  changes: Changes | null;
}

export type RunStatus = "pending" | "running" | "succeeded" | "failed" | "cancelled" | "interrupted";

export interface Analysis {
  id: number;
  project_id: number;
  status: RunStatus;
  step: string;
  error: string;
  source_input_id: number | null;
  version_id: number | null;
  /** Set when the input was unchanged and an earlier run's version was reused (no model call). */
  reused_from_run_id: number | null;
  input_hash: string;
  model: string;
  prompt_version: string;
  created_by: UserRef | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  model_calls: number;
  input_tokens: number;
  output_tokens: number;
}

export type ContextKind = "requirements" | "architecture_decision" | "standard" | "technology";

export interface ContextEntry {
  id: number;
  project_id: number;
  kind: ContextKind;
  title: string;
  content: string;
  active: boolean;
  source_requirement_version_id: number | null;
  created_by: UserRef | null;
  created_at: string;
  updated_at: string;
}

export interface UsageRun {
  id: number;
  status: RunStatus;
  version_id: number | null;
  model: string;
  prompt_version: string;
  created_by: UserRef | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  model_calls: number;
  input_tokens: number;
  output_tokens: number;
  duration_ms: number;
}

export interface Usage {
  totals: { runs: number; model_calls: number; input_tokens: number; output_tokens: number; duration_ms: number };
  runs: UsageRun[];
}

export interface Srs {
  version_id: number;
  number: number;
  status: "draft" | "approved";
  markdown: string;
}

export const ACTIVE_RUN: RunStatus[] = ["pending", "running"];
export const RESUMABLE_RUN: RunStatus[] = ["failed", "interrupted", "cancelled"];

export interface AuditEntry {
  id: number;
  action: string;
  user: UserRef | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AuditPage {
  entries: AuditEntry[];
  next_before: number | null;
}

// --- Stage 2: workflows, designs and approvals (tasks 19–22) ---------------------------------

export type WorkflowStatus = "pending" | "running" | "waiting_approval" | "succeeded" | "failed" | "cancelled";
export type TaskStatus = "blocked" | "ready" | "running" | "waiting_approval" | "succeeded" | "failed" | "cancelled";
export const ACTIVE_WORKFLOW: WorkflowStatus[] = ["pending", "running", "waiting_approval"];

export interface ExecutionSummary {
  id: number;
  status: RunStatus;
  step: string;
  error: string;
  model: string;
  prompt_version: string;
  input_hash: string;
  started_at: string | null;
  finished_at: string | null;
  model_calls: number;
  input_tokens: number;
  output_tokens: number;
}

export interface WorkflowTask {
  key: string;
  kind: "agent" | "approval_gate";
  agent: string;
  depends_on: string[];
  status: TaskStatus;
  attempts: number;
  max_attempts: number;
  error: string;
  output: { design_version_id?: number; rejected?: boolean; reused_from?: number };
  subject?: { type?: string; id?: number };
  execution: ExecutionSummary | null;
}

export interface Workflow {
  id: number;
  project_id: number;
  template: "design" | "design_update";
  status: WorkflowStatus;
  input: { requirement_version_id?: number; update?: boolean };
  error: string;
  created_by: UserRef | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  tasks: WorkflowTask[];
}

export type DesignKind = "architecture" | "database";

export interface StaleSection {
  section: string;
  reason: string;
  requirement_codes: string[];
  scope?: "additions" | "all";
}

export interface DesignSummary {
  id: number;
  project_id: number;
  kind: DesignKind;
  number: number;
  status: "draft" | "approved";
  requirement_version_id: number;
  requirement_version_number: number;
  architecture_version_id: number | null;
  based_on_id: number | null;
  execution_id: number | null;
  stale_sections: StaleSection[];
  created_by: UserRef;
  created_at: string;
  updated_at: string;
}

export interface Design extends DesignSummary {
  content: Record<string, any>;
  latest_decision: { user: UserRef; decision: "approved" | "rejected"; comment: string; created_at: string } | null;
  can_approve: boolean;
  approve_blocked_reason: string | null;
  prompt_version: string;
  model: string;
}

export interface ApprovalEntry {
  id: number;
  kind: "requirement" | DesignKind;
  decision: "approved" | "rejected";
  comment: string;
  user: UserRef;
  created_at: string;
  subject_type: string;
  subject_id: number;
  subject_number: number | null;
}
