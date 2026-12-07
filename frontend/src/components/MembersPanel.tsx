import { useState, type FormEvent } from "react";

import { errorMessage } from "../api/client";
import { api } from "../api/endpoints";
import type { Project, Role } from "../api/types";
import { useLoad } from "../hooks/useLoad";
import { FormError, Loading } from "./common";

export function MembersPanel({ project }: { project: Project }) {
  const isOwner = project.role === "owner";
  const { data: members, error, loading, reload } = useLoad(() => api.listMembers(project.id), [project.id]);
  const [username, setUsername] = useState("");
  const [role, setRole] = useState<Role>("viewer");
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

  function add(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      await api.addMember(project.id, username, role);
      setUsername("");
    });
  }

  if (loading) return <Loading />;
  return (
    <section className="card">
      <h2>Members</h2>
      <FormError message={error ?? actionError} />
      <table>
        <thead>
          <tr>
            <th>User</th>
            <th>Role</th>
            {isOwner && <th />}
          </tr>
        </thead>
        <tbody>
          {(members ?? []).map((m) => (
            <tr key={m.user.id}>
              <td>{m.user.username}</td>
              <td>
                {isOwner && m.role !== "owner" ? (
                  <select
                    aria-label={`Role of ${m.user.username}`}
                    value={m.role}
                    onChange={(e) => void act(() => api.updateMember(project.id, m.user.id, e.target.value as Role))}
                  >
                    <option value="editor">editor</option>
                    <option value="viewer">viewer</option>
                  </select>
                ) : (
                  m.role
                )}
              </td>
              {isOwner && (
                <td>
                  {m.role !== "owner" && (
                    <button type="button" className="link-button" onClick={() => void act(() => api.removeMember(project.id, m.user.id))}>
                      Remove {m.user.username}
                    </button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      {isOwner && (
        <form onSubmit={add} onInput={() => setActionError(null)} className="row form-inline">
          <label className="inline">
            Username <input value={username} onChange={(e) => setUsername(e.target.value)} required />
          </label>
          <label className="inline">
            Role{" "}
            <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
              <option value="viewer">viewer</option>
              <option value="editor">editor</option>
            </select>
          </label>
          <button type="submit">Add member</button>
        </form>
      )}
    </section>
  );
}
