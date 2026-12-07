import { ensureCsrf, request, send } from "./client";
import type {
  Analysis,
  ApprovalEntry,
  AuditPage,
  ContextEntry,
  Design,
  DesignKind,
  DesignSummary,
  ItemInput,
  Member,
  Project,
  RequirementFile,
  RequirementInput,
  Role,
  Srs,
  Usage,
  User,
  Version,
  VersionContent,
  VersionSummary,
  Workflow,
} from "./types";

export const api = {
  // Accounts. Login and register rotate the CSRF token, so fetch a fresh one afterwards.
  me: () => request<User>("GET", "/auth/me"),
  async login(login: string, password: string): Promise<User> {
    const user = await request<User>("POST", "/auth/login", { login, password });
    await ensureCsrf(true);
    return user;
  },
  async register(username: string, email: string, password: string): Promise<User> {
    const user = await request<User>("POST", "/auth/register", { username, email, password });
    await ensureCsrf(true);
    return user;
  },
  logout: () => request<void>("POST", "/auth/logout"),

  // Projects and members.
  listProjects: (status?: "active" | "archived") =>
    request<Project[]>("GET", status ? `/projects?status=${status}` : "/projects"),
  createProject: (name: string, description: string) => request<Project>("POST", "/projects", { name, description }),
  getProject: (id: number) => request<Project>("GET", `/projects/${id}`),
  updateProject: (id: number, changes: Partial<Pick<Project, "name" | "description" | "status">>) =>
    request<Project>("PATCH", `/projects/${id}`, changes),
  listMembers: (projectId: number) => request<Member[]>("GET", `/projects/${projectId}/members`),
  addMember: (projectId: number, username: string, role: Role) =>
    request<Member>("POST", `/projects/${projectId}/members`, { username, role }),
  updateMember: (projectId: number, userId: number, role: Role) =>
    request<Member>("PATCH", `/projects/${projectId}/members/${userId}`, { role }),
  removeMember: (projectId: number, userId: number) =>
    request<void>("DELETE", `/projects/${projectId}/members/${userId}`),

  // Requirements and analyses.
  submitRequirement: (projectId: number, text: string) =>
    request<RequirementInput>("POST", `/projects/${projectId}/requirements`, { text }),
  async uploadRequirementFile(projectId: number, file: File): Promise<{ file: RequirementFile; requirement: RequirementInput }> {
    const form = new FormData();
    form.append("file", file);
    return request("POST", `/projects/${projectId}/requirement-files`, form);
  },
  listRequirementFiles: (projectId: number) => request<RequirementFile[]>("GET", `/projects/${projectId}/requirement-files`),
  requirementFileUrl: (id: number) => `/api/requirement-files/${id}/download`,
  srsExportUrl: (versionId: number, format: "docx" | "pdf") => `/api/versions/${versionId}/export?format=${format}`,
  startAnalysis: (projectId: number, answers: { question_id: string; answer: string }[] = [], fresh = false) =>
    request<Analysis>("POST", `/projects/${projectId}/analyses`, fresh ? { answers, fresh } : { answers }),
  getAnalysis: (id: number) => request<Analysis>("GET", `/analyses/${id}`),
  cancelAnalysis: (id: number) => request<Analysis>("POST", `/analyses/${id}/cancel`),
  resumeAnalysis: (id: number) => request<Analysis>("POST", `/analyses/${id}/resume`),
  getUsage: (projectId: number) => request<Usage>("GET", `/projects/${projectId}/usage`),
  getAudit: (projectId: number, before?: number) =>
    request<AuditPage>("GET", `/projects/${projectId}/audit${before ? `?before=${before}` : ""}`),

  // Project context (task 18).
  listContext: (projectId: number, includeInactive = false) =>
    request<ContextEntry[]>("GET", `/projects/${projectId}/context${includeInactive ? "?include_inactive=true" : ""}`),
  addContext: (projectId: number, kind: "standard" | "technology", title: string, content: string) =>
    request<ContextEntry>("POST", `/projects/${projectId}/context`, { kind, title, content }),
  updateContext: (id: number, changes: Partial<Pick<ContextEntry, "title" | "content" | "active">>) =>
    request<ContextEntry>("PATCH", `/context/${id}`, changes),
  deactivateContext: (id: number) => request<ContextEntry>("DELETE", `/context/${id}`),

  // Design workflows, designs and approvals (tasks 19–22).
  startWorkflow: (projectId: number, template: "design" | "design_update", requirementVersionId: number) =>
    request<Workflow>("POST", `/projects/${projectId}/workflows`, { template, requirement_version_id: requirementVersionId }),
  listWorkflows: (projectId: number) => request<Workflow[]>("GET", `/projects/${projectId}/workflows`),
  getWorkflow: (id: number) => request<Workflow>("GET", `/workflows/${id}`),
  cancelWorkflow: (id: number) => request<Workflow>("POST", `/workflows/${id}/cancel`),
  resumeWorkflow: (id: number) => request<Workflow>("POST", `/workflows/${id}/resume`),
  listApprovals: (projectId: number) => request<ApprovalEntry[]>("GET", `/projects/${projectId}/approvals`),
  listDesigns: (projectId: number, kind?: DesignKind) =>
    request<DesignSummary[]>("GET", `/projects/${projectId}/designs${kind ? `?kind=${kind}` : ""}`),
  getDesign: (id: number) => request<Design>("GET", `/designs/${id}`),
  /** Returns the saved design and whether the edit created a new draft (it was approved). */
  async editDesign(id: number, content: Record<string, unknown>, updatedAt: string): Promise<{ design: Design; createdNewDraft: boolean }> {
    const { status, data } = await send<Design>("PATCH", `/designs/${id}`, { content, updated_at: updatedAt });
    return { design: data, createdNewDraft: status === 201 };
  },
  approveDesign: (id: number, comment: string) => request<Design>("POST", `/designs/${id}/approve`, { comment }),
  rejectDesign: (id: number, comment: string) => request<Design>("POST", `/designs/${id}/reject`, { comment }),
  designSqlUrl: (id: number) => `/api/designs/${id}/sql`,

  // Versions.
  listVersions: (projectId: number) => request<VersionSummary[]>("GET", `/projects/${projectId}/versions`),
  getVersion: (id: number) => request<Version>("GET", `/versions/${id}`),
  /** Returns the saved version and whether the edit created a new draft (it was approved). */
  async editVersion(
    id: number,
    content: VersionContent,
    items: ItemInput[],
    updatedAt: string,
  ): Promise<{ version: Version; createdNewDraft: boolean }> {
    const { status, data } = await send<Version>("PATCH", `/versions/${id}`, {
      content,
      items,
      updated_at: updatedAt,
    });
    return { version: data, createdNewDraft: status === 201 };
  },
  approveVersion: (id: number, comment: string) => request<Version>("POST", `/versions/${id}/approve`, { comment }),
  getSrs: (id: number) => request<Srs>("GET", `/versions/${id}/srs`),
};
