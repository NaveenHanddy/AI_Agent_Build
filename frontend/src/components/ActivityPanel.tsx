import { useState } from "react";

import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { AuditEntry } from "../api/types";
import { useLoad } from "../hooks/useLoad";
import { ErrorMessage, FormError, formatDate, Loading } from "./common";

const ACTION_TEXT: Record<string, string> = {
  "project.created": "created the project",
  "project.updated": "edited the project",
  "project.archived": "archived the project",
  "project.restored": "restored the project",
  "member.added": "added a member",
  "member.role_changed": "changed a member's role",
  "member.removed": "removed a member",
  "requirement.submitted": "submitted requirement text",
  "analysis.started": "started an analysis",
  "analysis.succeeded": "analysis finished",
  "analysis.failed": "analysis failed",
  "analysis.cancelled": "cancelled an analysis",
  "analysis.resumed": "resumed an analysis",
  "analysis.interrupted": "analysis interrupted",
  "version.edited": "edited a version",
  "version.draft_created": "created a new draft",
  "version.approved": "approved a version",
  "version.exported": "exported the SRS",
  "requirement.file_uploaded": "uploaded a requirement file",
  "requirement.file_rejected": "upload refused",
  "context.added": "added project context",
  "context.updated": "edited project context",
  "context.deactivated": "deactivated project context",
  "design.edited": "edited a design",
  "design.draft_created": "created a new design draft",
  "design.approved": "approved a design",
  "design.rejected": "rejected a design",
  "design.marked_stale": "design out of date",
  "workflow.started": "started a design workflow",
  "workflow.waiting_approval": "workflow waiting for approval",
  "workflow.gate_approved": "approved a workflow step",
  "workflow.gate_rejected": "rejected a workflow step",
  "workflow.gate_skipped": "workflow step already approved",
  "workflow.task_retried": "workflow step retried",
  "workflow.succeeded": "workflow finished",
  "workflow.failed": "workflow failed",
  "workflow.cancelled": "cancelled a workflow",
  "workflow.resumed": "resumed a workflow",
};

function describe(details: Record<string, unknown>): string {
  return Object.entries(details)
    .map(([key, value]) => `${key.replace(/_/g, " ")}: ${Array.isArray(value) ? value.join(", ") : String(value)}`)
    .join(" · ");
}

/** The project's audit log, newest first (owners only). */
export function ActivityPanel({ projectId }: { projectId: number }) {
  const { data, error, loading } = useLoad(() => api.getAudit(projectId), [projectId]);
  const [more, setMore] = useState<AuditEntry[]>([]);
  const [next, setNext] = useState<number | null | undefined>(undefined);
  const [moreError, setMoreError] = useState<string | null>(null);

  if (loading) return <Loading />;
  if (!data) return <ErrorMessage message={error} />;
  const entries = [...data.entries, ...more];
  const nextBefore = next === undefined ? data.next_before : next;

  async function loadMore() {
    if (!nextBefore) return;
    setMoreError(null);
    try {
      const page = await api.getAudit(projectId, nextBefore);
      setMore((current) => [...current, ...page.entries]);
      setNext(page.next_before);
    } catch (err) {
      setMoreError(errorMessage(err));
    }
  }

  return (
    <section className="card">
      <h2>Activity</h2>
      {entries.length ? (
        <table>
          <thead>
            <tr>
              <th>When</th>
              <th>Who</th>
              <th>What</th>
              <th>Details</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((e) => (
              <tr key={e.id}>
                <td>{formatDate(e.created_at)}</td>
                <td>{e.user?.username ?? "system"}</td>
                <td title={e.action}>{ACTION_TEXT[e.action] ?? e.action}</td>
                <td className="muted">{describe(e.details)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="muted">No activity yet.</p>
      )}
      <FormError message={moreError} />
      {nextBefore && (
        <button type="button" className="secondary" onClick={() => void loadMore()}>
          Show older
        </button>
      )}
    </section>
  );
}
