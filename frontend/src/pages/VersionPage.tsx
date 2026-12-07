import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { Project, Version } from "../api/types";
import { Badge, ErrorMessage, FormError, formatDate, Loading, STATUS_TONE } from "../components/common";
import { ItemList } from "../components/ItemList";
import { needsTarget } from "../components/items";
import { SrsView } from "../components/SrsView";
import { VersionEditor } from "../components/VersionEditor";
import { useLoad } from "../hooks/useLoad";

export function VersionPage() {
  const versionId = Number(useParams().versionId);
  const navigate = useNavigate();
  const { data, error, loading, setData } = useLoad(async () => {
    const version = await api.getVersion(versionId);
    const project = await api.getProject(version.project_id);
    return { version, project };
  }, [versionId]);
  const [tab, setTab] = useState<"requirements" | "srs">("requirements");
  const [editing, setEditing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  if (loading) return <Loading />;
  if (!data) return <ErrorMessage message={error ?? "Version not found."} />;
  const { version, project } = data;
  const canEdit = project.role !== "viewer" && project.status === "active";

  function saved(next: Version, createdNewDraft: boolean) {
    setEditing(false);
    if (createdNewDraft) {
      setNotice(`Saved as new draft version ${next.number}.`);
      navigate(`/versions/${next.id}`);
    } else {
      setNotice("Changes saved.");
      setData({ version: next, project });
    }
  }

  return (
    <>
      <p>
        <Link to={`/projects/${project.id}?tab=versions`}>← {project.name}</Link>
      </p>
      <div className="row">
        <h1>Version {version.number}</h1>
        <Badge tone={STATUS_TONE[version.status]}>{version.status}</Badge>
        <span className="spacer" />
        {canEdit && !editing && (
          <button type="button" onClick={() => { setNotice(null); setEditing(true); }}>
            {version.status === "approved" ? "Edit as new draft" : "Edit"}
          </button>
        )}
      </div>
      <p className="muted">
        Created {formatDate(version.created_at)} by {version.created_by.username}
        {version.based_on_id ? (
          <>
            {" "}· based on <Link to={`/versions/${version.based_on_id}`}>version {version.changes?.based_on_number ?? ""}</Link>
          </>
        ) : (
          " · from an analysis"
        )}
      </p>
      {version.approval && (
        <p className="success">
          Approved by {version.approval.user.username} on {formatDate(version.approval.created_at)}
          {version.approval.comment && <>: “{version.approval.comment}”</>}
        </p>
      )}
      {version.changes && (
        <p className="muted" data-testid="changes">
          Compared with version {version.changes.based_on_number}: {version.changes.added.length} added
          {version.changes.added.length ? ` (${version.changes.added.join(", ")})` : ""}, {version.changes.removed.length} removed
          {version.changes.removed.length ? ` (${version.changes.removed.join(", ")})` : ""}, {version.changes.changed.length} changed
          {version.changes.changed.length ? ` (${version.changes.changed.join(", ")})` : ""}.
        </p>
      )}
      {notice && <p className="success">{notice}</p>}

      {editing ? (
        <VersionEditor version={version} onSaved={saved} onCancel={() => setEditing(false)} />
      ) : (
        <>
          <nav className="tabs" role="tablist">
            <button type="button" role="tab" aria-selected={tab === "requirements"} onClick={() => setTab("requirements")}>
              Requirements
            </button>
            <button type="button" role="tab" aria-selected={tab === "srs"} onClick={() => setTab("srs")}>
              SRS document
            </button>
          </nav>
          {tab === "requirements" ? (
            <>
              <ContentSummary version={version} />
              <ItemList items={version.items} changed={version.changes?.changed} />
              <ApprovePanel version={version} project={project} onApproved={(v) => setData({ version: v, project })} />
            </>
          ) : (
            <SrsView versionId={version.id} projectName={project.name} />
          )}
        </>
      )}
    </>
  );
}

function ContentSummary({ version }: { version: Version }) {
  const { content } = version;
  return (
    <section className="card">
      <h2>Overview</h2>
      <p className="pre-line">{content.overview || "—"}</p>
      {content.modules.length > 0 && (
        <>
          <p className="label">Modules</p>
          <ul>
            {content.modules.map((m) => (
              <li key={m.name}>
                <strong>{m.name}</strong>
                {m.description && `: ${m.description}`}
              </li>
            ))}
          </ul>
        </>
      )}
      {content.assumptions.length > 0 && (
        <>
          <p className="label">Assumptions</p>
          <ul>
            {content.assumptions.map((a, i) => (
              <li key={i}>{a}</li>
            ))}
          </ul>
        </>
      )}
      {content.dependencies.length > 0 && (
        <>
          <p className="label">Dependencies</p>
          <ul>
            {content.dependencies.map((d, i) => (
              <li key={i}>{d}</li>
            ))}
          </ul>
        </>
      )}
      {content.clarification_questions.length > 0 && (
        <>
          <p className="label">Open questions</p>
          <ul>
            {content.clarification_questions.map((q) => (
              <li key={q.id}>
                {q.id}. {q.question}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function ApprovePanel({ version, project, onApproved }: { version: Version; project: Project; onApproved: (v: Version) => void }) {
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (version.status !== "draft" || project.role !== "owner" || project.status !== "active") return null;
  const missing = version.items.filter(needsTarget).map((i) => i.code);

  async function approve() {
    setBusy(true);
    setError(null);
    try {
      onApproved(await api.approveVersion(version.id, comment));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card form" onInput={() => setError(null)}>
      <h2>Approve this version</h2>
      <p className="muted">Approval makes version {version.number} read-only and saves its SRS document.</p>
      {missing.length > 0 && (
        <p className="notice" role="status">
          These non-functional requirements need a measurable target before approval: {missing.join(", ")}. Edit the version to add them.
        </p>
      )}
      <label>
        Comment (optional)
        <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={2} maxLength={5000} />
      </label>
      <FormError message={error} />
      <button type="button" onClick={() => void approve()} disabled={busy || missing.length > 0}>
        Approve version {version.number}
      </button>
    </section>
  );
}
