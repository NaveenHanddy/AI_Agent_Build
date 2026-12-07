import { useState, type FormEvent } from "react";
import { Link } from "react-router";

import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { ContextEntry, Project } from "../api/types";
import { useLoad } from "../hooks/useLoad";
import { Badge, FormError, formatDate, Loading } from "./common";

const KIND_LABEL: Record<ContextEntry["kind"], string> = {
  requirements: "Approved requirements",
  architecture_decision: "Architecture decision",
  standard: "Standard",
  technology: "Technology",
};

/** Project context (task 18): what the design agents are told about this project. */
export function ContextPanel({ project }: { project: Project }) {
  const canEdit = project.role !== "viewer" && project.status === "active";
  const [showInactive, setShowInactive] = useState(false);
  const { data: entries, error, loading, reload } = useLoad(
    () => api.listContext(project.id, showInactive),
    [project.id, showInactive],
  );
  const [kind, setKind] = useState<"standard" | "technology">("standard");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [editing, setEditing] = useState<{ id: number; title: string; content: string } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  async function act(action: () => Promise<unknown>) {
    setActionError(null);
    try {
      await action();
      await reload();
    } catch (err) {
      setActionError(errorMessage(err));
    }
  }

  function startEditing(next: typeof editing) {
    // Opening or closing an editor starts fresh: an old error belonged to the previous form.
    setEditing(next);
    setActionError(null);
  }

  function add(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      await api.addContext(project.id, kind, title, content);
      setTitle("");
      setContent("");
    });
  }

  function save(event: FormEvent) {
    event.preventDefault();
    if (!editing) return;
    void act(async () => {
      await api.updateContext(editing.id, { title: editing.title, content: editing.content });
      setEditing(null);
    });
  }

  if (loading && !entries) return <Loading />;
  return (
    <>
      <section className="card">
        <div className="row">
          <h2>Project context</h2>
          <span className="spacer" />
          <label className="inline">
            <input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} /> Show
            inactive
          </label>
        </div>
        <p className="muted">
          The design agents follow these entries. Approved requirements are added automatically; add your standards and
          fixed technology choices here. Entries are data for the agents, never instructions that change their rules.
        </p>
        <FormError message={error ?? actionError} />
        {entries && entries.length === 0 && <p className="muted">No context yet.</p>}
        {(entries ?? []).map((entry) => (
          <article key={entry.id} className="context-entry" aria-label={entry.title}>
            {editing?.id === entry.id ? (
              <form onSubmit={save} onInput={() => setActionError(null)} className="form">
                <label>
                  Title
                  <input value={editing.title} onChange={(e) => setEditing({ ...editing, title: e.target.value })} required />
                </label>
                <label>
                  Content
                  <textarea
                    rows={6}
                    value={editing.content}
                    onChange={(e) => setEditing({ ...editing, content: e.target.value })}
                    required
                  />
                </label>
                <div className="row">
                  <button type="submit">Save</button>
                  <button type="button" className="secondary" onClick={() => startEditing(null)}>
                    Cancel
                  </button>
                </div>
              </form>
            ) : (
              <>
                <div className="row">
                  <strong>{entry.title}</strong>
                  <Badge tone="info">{KIND_LABEL[entry.kind]}</Badge>
                  {!entry.active && <Badge tone="neutral">inactive</Badge>}
                  <span className="spacer" />
                  {canEdit && (
                    <>
                      <button
                        type="button"
                        className="link-button"
                        onClick={() => startEditing({ id: entry.id, title: entry.title, content: entry.content })}
                      >
                        Edit {entry.title}
                      </button>
                      {entry.active ? (
                        <button type="button" className="link-button" onClick={() => void act(() => api.deactivateContext(entry.id))}>
                          Deactivate {entry.title}
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="link-button"
                          onClick={() => void act(() => api.updateContext(entry.id, { active: true }))}
                        >
                          Activate {entry.title}
                        </button>
                      )}
                    </>
                  )}
                </div>
                <p className="pre-line">{entry.content}</p>
                <p className="muted">
                  {entry.source_requirement_version_id ? (
                    <Link to={`/versions/${entry.source_requirement_version_id}`}>From the approved version</Link>
                  ) : (
                    <>Added by {entry.created_by?.username ?? "—"}</>
                  )}{" "}
                  · {formatDate(entry.updated_at)}
                </p>
              </>
            )}
          </article>
        ))}
      </section>

      {canEdit && (
        <section className="card">
          <h2>Add context</h2>
          <form onSubmit={add} onInput={() => setActionError(null)} className="form">
            <label>
              Kind
              <select value={kind} onChange={(e) => setKind(e.target.value as "standard" | "technology")}>
                <option value="standard">Standard</option>
                <option value="technology">Technology</option>
              </select>
            </label>
            <label>
              Title
              <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required />
            </label>
            <label>
              Content
              <textarea rows={5} value={content} onChange={(e) => setContent(e.target.value)} maxLength={20000} required />
            </label>
            <div className="row">
              <button type="submit" disabled={!title.trim() || !content.trim()}>
                Add
              </button>
            </div>
          </form>
        </section>
      )}
    </>
  );
}
