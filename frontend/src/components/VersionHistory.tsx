import { Link } from "react-router";

import { api } from "../api/endpoints";
import { useLoad } from "../hooks/useLoad";
import { Badge, ErrorMessage, formatDate, Loading, STATUS_TONE } from "./common";

export function VersionHistory({ projectId }: { projectId: number }) {
  const { data: versions, error, loading } = useLoad(() => api.listVersions(projectId), [projectId]);
  if (loading) return <Loading />;
  const numberOf = new Map((versions ?? []).map((v) => [v.id, v.number]));

  return (
    <section className="card">
      <h2>Versions</h2>
      <ErrorMessage message={error} />
      {versions && versions.length > 0 ? (
        <table>
          <thead>
            <tr>
              <th>Version</th>
              <th>Status</th>
              <th>Requirements</th>
              <th>Based on</th>
              <th>Created</th>
              <th>Approved</th>
            </tr>
          </thead>
          <tbody>
            {versions.map((v) => (
              <tr key={v.id}>
                <td>
                  <Link to={`/versions/${v.id}`}>Version {v.number}</Link>
                </td>
                <td>
                  <Badge tone={STATUS_TONE[v.status]}>{v.status}</Badge>
                </td>
                <td>{v.item_count}</td>
                <td>{v.based_on_id ? `Version ${numberOf.get(v.based_on_id) ?? "?"}` : "Analysis"}</td>
                <td>
                  {formatDate(v.created_at)} by {v.created_by.username}
                </td>
                <td>{v.approval ? `${formatDate(v.approval.created_at)} by ${v.approval.user.username}` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="muted">No versions yet. Run an analysis to create the first draft.</p>
      )}
    </section>
  );
}
