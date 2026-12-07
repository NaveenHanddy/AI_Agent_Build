import { useState, type FormEvent } from "react";

import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { Project } from "../api/types";
import { FormError } from "./common";

export function ProjectSettings({ project, onSaved }: { project: Project; onSaved: (project: Project) => void }) {
  const canEdit = project.role !== "viewer" && project.status === "active";
  const isOwner = project.role === "owner";
  const [name, setName] = useState(project.name);
  const [description, setDescription] = useState(project.description);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  async function act(action: () => Promise<Project>, done: string) {
    setError(null);
    setMessage(null);
    try {
      onSaved(await action());
      setMessage(done);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    void act(() => api.updateProject(project.id, { name, description }), "Saved.");
  }

  return (
    <section className="card">
      <h2>Settings</h2>
      {canEdit ? (
        <form
          onSubmit={save}
          onInput={() => {
            setError(null);
            setMessage(null);
          }}
          className="form"
        >
          <label>
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required />
          </label>
          <label>
            Description
            <textarea value={description} onChange={(e) => setDescription(e.target.value)} maxLength={5000} rows={3} />
          </label>
          <button type="submit">Save changes</button>
        </form>
      ) : (
        <p className="muted">
          {project.status === "archived" ? "Archived projects cannot be edited." : "Only owners and editors can edit the project."}
        </p>
      )}
      {isOwner && (
        <div className="danger-zone">
          {project.status === "active" ? (
            <button type="button" className="secondary" onClick={() => void act(() => api.updateProject(project.id, { status: "archived" }), "Project archived.")}>
              Archive project
            </button>
          ) : (
            <button type="button" onClick={() => void act(() => api.updateProject(project.id, { status: "active" }), "Project restored.")}>
              Restore project
            </button>
          )}
        </div>
      )}
      <FormError message={error} />
      {message && <p className="success">{message}</p>}
    </section>
  );
}
