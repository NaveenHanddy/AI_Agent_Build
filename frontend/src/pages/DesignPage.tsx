import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { Design, Project } from "../api/types";
import { Badge, ErrorMessage, FormError, formatDate, Loading, STATUS_TONE } from "../components/common";
import { ArchitectureView, DatabaseView } from "../components/DesignContent";
import { useLoad } from "../hooks/useLoad";

const TITLE = { architecture: "Architecture", database: "Database design" } as const;

export function DesignPage() {
  const designId = Number(useParams().designId);
  const navigate = useNavigate();
  const { data, error, loading, setData } = useLoad(async () => {
    const design = await api.getDesign(designId);
    const project = await api.getProject(design.project_id);
    return { design, project };
  }, [designId]);
  const [editing, setEditing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const stale = useMemo(() => new Map((data?.design.stale_sections ?? []).map((s) => [s.section, s])), [data]);

  if (loading) return <Loading />;
  if (!data) return <ErrorMessage message={error ?? "Design not found."} />;
  const { design, project } = data;
  const canEdit = project.role !== "viewer" && project.status === "active";
  const documentNotes = design.stale_sections.filter((s) => s.section === "document");
  const sectionNotes = design.stale_sections.filter((s) => s.section !== "document");

  function saved(next: Design, createdNewDraft: boolean) {
    setEditing(false);
    if (createdNewDraft) {
      setNotice(`Saved as new draft version ${next.number}.`);
      navigate(`/designs/${next.id}`);
    } else {
      setNotice("Changes saved.");
      setData({ design: next, project });
    }
  }

  return (
    <>
      <p>
        <Link to={`/projects/${project.id}?tab=design`}>← {project.name}</Link>
      </p>
      <div className="row">
        <h1>
          {TITLE[design.kind]} v{design.number}
        </h1>
        <Badge tone={STATUS_TONE[design.status]}>{design.status}</Badge>
        <span className="spacer" />
        {design.kind === "database" && (
          <a href={api.designSqlUrl(design.id)} download>
            Download SQL script
          </a>
        )}
        {canEdit && !editing && (
          <button type="button" onClick={() => { setNotice(null); setEditing(true); }}>
            {design.status === "approved" ? "Edit as new draft" : "Edit"}
          </button>
        )}
      </div>
      <p className="muted">
        Created {formatDate(design.created_at)} by {design.created_by.username} · from{" "}
        <Link to={`/versions/${design.requirement_version_id}`}>requirements v{design.requirement_version_number}</Link>
        {design.architecture_version_id && (
          <>
            {" "}· made from <Link to={`/designs/${design.architecture_version_id}`}>this architecture</Link>
          </>
        )}
        {design.based_on_id && (
          <>
            {" "}· based on <Link to={`/designs/${design.based_on_id}`}>an earlier version</Link>
          </>
        )}
        {design.prompt_version && ` · ${design.model}, prompt ${design.prompt_version}`}
      </p>
      {design.latest_decision && (
        <p className={design.latest_decision.decision === "approved" ? "success" : "error"}>
          {design.latest_decision.decision === "approved" ? "Approved" : "Rejected"} by {design.latest_decision.user.username} on{" "}
          {formatDate(design.latest_decision.created_at)}
          {design.latest_decision.comment && <>: “{design.latest_decision.comment}”</>}
        </p>
      )}
      {design.stale_sections.length > 0 && (
        <div className="notice" role="status" aria-label="Out of date">
          <p>The requirements changed after this design was approved. Out of date:</p>
          <ul>
            {sectionNotes.map((s) => (
              <li key={s.section}>
                {s.section}: {s.reason}
              </li>
            ))}
            {documentNotes.map((s, i) => (
              <li key={`doc${i}`}>{s.reason}</li>
            ))}
          </ul>
          <p>Run “Update designs” in the project’s Design tab to redo only these parts.</p>
        </div>
      )}
      {notice && <p className="success">{notice}</p>}

      {editing ? (
        <DesignEditor design={design} onSaved={saved} onCancel={() => setEditing(false)} />
      ) : (
        <>
          {design.kind === "architecture" ? (
            <ArchitectureView content={design.content} stale={stale} />
          ) : (
            <DatabaseView content={design.content} stale={stale} />
          )}
          <DecidePanel design={design} project={project} onDecided={(d) => setData({ design: d, project })} />
        </>
      )}
    </>
  );
}

/**
 * The design as JSON. The backend runs the schema and every consistency check on save and
 * says what is wrong; ids may be left empty for new sections.
 */
function DesignEditor({ design, onSaved, onCancel }: { design: Design; onSaved: (d: Design, created: boolean) => void; onCancel: () => void }) {
  const [text, setText] = useState(() => JSON.stringify(design.content, null, 2));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function save() {
    let content: Record<string, unknown>;
    try {
      content = JSON.parse(text);
    } catch {
      setError("This is not valid JSON.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { design: next, createdNewDraft } = await api.editDesign(design.id, content, design.updated_at);
      onSaved(next, createdNewDraft);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card form" onInput={() => setError(null)}>
      <h2>Edit design</h2>
      <p className="muted">
        {design.status === "approved"
          ? "Saving makes a new draft; the approved version stays as it is."
          : "Leave the id empty for a new section; existing ids are kept by name."}
      </p>
      <label>
        Design (JSON)
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={30} spellCheck={false} className="code" />
      </label>
      <FormError message={error} />
      <div className="row">
        <button type="button" onClick={() => void save()} disabled={busy}>
          Save
        </button>
        <button type="button" onClick={onCancel} disabled={busy}>
          Cancel
        </button>
      </div>
    </section>
  );
}

function DecidePanel({ design, project, onDecided }: { design: Design; project: Project; onDecided: (d: Design) => void }) {
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (design.status !== "draft" || project.role !== "owner" || project.status !== "active") return null;

  async function decide(approve: boolean) {
    setBusy(true);
    setError(null);
    try {
      onDecided(await (approve ? api.approveDesign : api.rejectDesign)(design.id, comment));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card form" onInput={() => setError(null)}>
      <h2>Approve or reject</h2>
      <p className="muted">
        Approval makes version {design.number} read-only and lets a waiting workflow continue. Rejection stops the workflow;
        resume it to have the agent try again.
      </p>
      {design.approve_blocked_reason && (
        <p className="notice" role="status">
          {design.approve_blocked_reason}
        </p>
      )}
      <label>
        Comment (optional)
        <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={2} maxLength={5000} />
      </label>
      <FormError message={error} />
      <div className="row">
        <button type="button" onClick={() => void decide(true)} disabled={busy || !design.can_approve}>
          Approve version {design.number}
        </button>
        <button type="button" onClick={() => void decide(false)} disabled={busy}>
          Reject
        </button>
      </div>
    </section>
  );
}
