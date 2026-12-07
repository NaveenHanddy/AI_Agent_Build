import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";

import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import { Badge, ErrorMessage, FormError, formatDate, Loading, STATUS_TONE } from "../components/common";
import { useLoad } from "../hooks/useLoad";

type Filter = "active" | "archived" | "all";

export function ProjectsPage() {
  const navigate = useNavigate();
  const [filter, setFilter] = useState<Filter>("active");
  const { data: projects, error, loading } = useLoad(
    () => api.listProjects(filter === "all" ? undefined : filter),
    [filter],
  );
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [createError, setCreateError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function create(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setCreateError(null);
    try {
      const project = await api.createProject(name, description);
      navigate(`/projects/${project.id}`);
    } catch (err) {
      setCreateError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Projects</h1>
      <section className="card">
        <div className="row">
          <h2>Your projects</h2>
          <span className="spacer" />
          <label className="inline">
            Show{" "}
            <select value={filter} onChange={(e) => setFilter(e.target.value as Filter)}>
              <option value="active">Active</option>
              <option value="archived">Archived</option>
              <option value="all">All</option>
            </select>
          </label>
        </div>
        <ErrorMessage message={error} />
        {loading ? (
          <Loading />
        ) : projects && projects.length > 0 ? (
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Your role</th>
                <th>Status</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {projects.map((p) => (
                <tr key={p.id}>
                  <td>
                    <Link to={`/projects/${p.id}`}>{p.name}</Link>
                  </td>
                  <td>{p.role}</td>
                  <td>
                    <Badge tone={STATUS_TONE[p.status]}>{p.status}</Badge>
                  </td>
                  <td>{formatDate(p.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">No projects yet.</p>
        )}
      </section>

      <section className="card">
        <h2>New project</h2>
        <form onSubmit={create} onInput={() => setCreateError(null)} className="form">
          <label>
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required />
          </label>
          <label>
            Description
            <textarea value={description} onChange={(e) => setDescription(e.target.value)} maxLength={5000} rows={3} />
          </label>
          <FormError message={createError} />
          <button type="submit" disabled={busy}>
            Create project
          </button>
        </form>
      </section>
    </>
  );
}
