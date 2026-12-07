import { useState } from "react";
import { Link } from "react-router";

import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import { ACTIVE_WORKFLOW, type DesignSummary, type Project, type Workflow, type WorkflowTask } from "../api/types";
import { Badge, ErrorMessage, FormError, formatDate, Loading, STATUS_TONE } from "./common";
import { useLoad } from "../hooks/useLoad";
import { usePolling } from "../hooks/usePolling";

const TASK_LABEL: Record<string, string> = {
  architecture: "Architecture design",
  architecture_approval: "Architecture approval",
  database: "Database design",
  database_approval: "Database approval",
};

const TONE: Record<string, "neutral" | "good" | "warn" | "bad" | "info"> = {
  ...STATUS_TONE,
  blocked: "neutral",
  ready: "info",
  waiting_approval: "warn",
};

const label = (status: string) => status.replace(/_/g, " ");

/** The Design tab: start the design workflow, follow its progress and gates, and open the designs. */
export function DesignPanel({ project }: { project: Project }) {
  const { data, error, loading, reload } = useLoad(async () => {
    const [workflows, designs, versions, approvals] = await Promise.all([
      api.listWorkflows(project.id),
      api.listDesigns(project.id),
      api.listVersions(project.id),
      api.listApprovals(project.id),
    ]);
    return { workflows, designs, versions, approvals };
  }, [project.id]);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const latest = data?.workflows[0];
  usePolling(() => void reload(), 2000, !!latest && ACTIVE_WORKFLOW.includes(latest.status));

  if (loading && !data) return <Loading />;
  if (!data) return <ErrorMessage message={error} />;
  const canEdit = project.role !== "viewer" && project.status === "active";
  const approvedRequirements = data.versions.filter((v) => v.status === "approved").sort((a, b) => b.number - a.number)[0];
  const active = latest && ACTIVE_WORKFLOW.includes(latest.status) ? latest : undefined;
  const stale = latestApproved(data.designs).filter((d) => d.stale_sections.length > 0);

  async function act(action: () => Promise<unknown>) {
    setBusy(true);
    setActionError(null);
    try {
      await action();
      await reload();
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {stale.length > 0 && (
        <p className="notice" role="status">
          The requirements changed after these designs were approved:{" "}
          {stale.map((d) => `${d.kind} v${d.number} (${d.stale_sections.length} out of date)`).join(", ")}.
          {canEdit && !active && " Update them to redo only the affected sections."}
        </p>
      )}
      {canEdit && !active && (
        <section className="card">
          <h2>Design workflow</h2>
          {approvedRequirements ? (
            <>
              <p className="muted">
                Makes the architecture, then, after you approve it, the database design, from requirements version{" "}
                {approvedRequirements.number}.
              </p>
              <div className="row">
                <button type="button" disabled={busy} onClick={() => void act(() => api.startWorkflow(project.id, "design", approvedRequirements.id))}>
                  Start design
                </button>
                {stale.length > 0 && (
                  <button type="button" disabled={busy} onClick={() => void act(() => api.startWorkflow(project.id, "design_update", approvedRequirements.id))}>
                    Update designs
                  </button>
                )}
              </div>
            </>
          ) : (
            <p className="muted">Approve a requirements version first.</p>
          )}
        </section>
      )}
      <FormError message={actionError} />
      {latest && <WorkflowProgress workflow={latest} canEdit={canEdit} busy={busy} act={act} />}
      <DesignList title="Architecture" designs={data.designs.filter((d) => d.kind === "architecture")} />
      <DesignList title="Database" designs={data.designs.filter((d) => d.kind === "database")} />
      <section className="card">
        <h2>Approval history</h2>
        {data.approvals.length === 0 ? (
          <p className="muted">No decisions yet.</p>
        ) : (
          <ul aria-label="Approval history">
            {data.approvals.map((a) => (
              <li key={a.id}>
                <Badge tone={a.decision === "approved" ? "good" : "bad"}>{a.decision}</Badge> {a.kind}
                {a.subject_number !== null && ` v${a.subject_number}`} by{" "}
                {a.user.username}, {formatDate(a.created_at)}
                {a.comment && <span className="muted"> “{a.comment}”</span>}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

function latestApproved(designs: DesignSummary[]): DesignSummary[] {
  return (["architecture", "database"] as const)
    .map((kind) => designs.filter((d) => d.kind === kind && d.status === "approved").sort((a, b) => b.number - a.number)[0])
    .filter((d): d is DesignSummary => !!d);
}

function WorkflowProgress({
  workflow,
  canEdit,
  busy,
  act,
}: {
  workflow: Workflow;
  canEdit: boolean;
  busy: boolean;
  act: (action: () => Promise<unknown>) => Promise<void>;
}) {
  const active = ACTIVE_WORKFLOW.includes(workflow.status);
  return (
    <section className="card" aria-label="Workflow progress">
      <div className="row">
        <h2>{workflow.template === "design_update" ? "Design update" : "Design workflow"}</h2>
        <Badge tone={TONE[workflow.status]}>{label(workflow.status)}</Badge>
        <span className="spacer" />
        {canEdit && active && (
          <button type="button" disabled={busy} onClick={() => void act(() => api.cancelWorkflow(workflow.id))}>
            Cancel
          </button>
        )}
        {canEdit && (workflow.status === "failed" || workflow.status === "cancelled") && (
          <button type="button" disabled={busy} onClick={() => void act(() => api.resumeWorkflow(workflow.id))}>
            Resume
          </button>
        )}
      </div>
      <p className="muted">
        Started {formatDate(workflow.created_at)}
        {workflow.created_by && ` by ${workflow.created_by.username}`}
      </p>
      {workflow.error && <p className="error">{workflow.error}</p>}
      <ol className="steps">
        {workflow.tasks.map((task) => (
          <TaskRow key={task.key} task={task} tasks={workflow.tasks} />
        ))}
      </ol>
    </section>
  );
}

function TaskRow({ task, tasks }: { task: WorkflowTask; tasks: WorkflowTask[] }) {
  // A gate waits on the design its agent step produced.
  const designId =
    task.output.design_version_id ??
    (task.kind === "approval_gate" ? tasks.find((t) => t.key === task.depends_on[0])?.output.design_version_id : undefined);
  return (
    <li>
      <strong>{TASK_LABEL[task.key] ?? task.key}</strong> <Badge tone={TONE[task.status]}>{label(task.status)}</Badge>
      {task.status === "running" && task.execution?.step && <span className="muted"> {task.execution.step}</span>}
      {task.attempts > 1 && <span className="muted"> attempt {task.attempts} of {task.max_attempts}</span>}
      {task.status === "waiting_approval" && designId && (
        <>
          {" "}
          <Link to={`/designs/${designId}`}>Review and decide</Link>
        </>
      )}
      {task.kind === "agent" && task.status === "succeeded" && designId && (
        <>
          {" "}
          <Link to={`/designs/${designId}`}>Open design</Link>
        </>
      )}
      {task.error && <p className="error">{task.error}</p>}
    </li>
  );
}

function DesignList({ title, designs }: { title: string; designs: DesignSummary[] }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      {designs.length === 0 ? (
        <p className="muted">None yet.</p>
      ) : (
        <ul aria-label={`${title} versions`}>
          {designs.map((d) => (
            <li key={d.id}>
              <Link to={`/designs/${d.id}`}>
                {title} v{d.number}
              </Link>{" "}
              <Badge tone={STATUS_TONE[d.status]}>{d.status}</Badge>
              {d.stale_sections.length > 0 && <Badge tone="warn">out of date</Badge>}
              <span className="muted">
                {" "}
                from requirements v{d.requirement_version_number} · {formatDate(d.created_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
