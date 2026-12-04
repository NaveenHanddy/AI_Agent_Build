import { Link } from "react-router";

import { api } from "../api/endpoints";
import { useLoad } from "../hooks/useLoad";
import { Badge, ErrorMessage, formatDate, Loading, STATUS_TONE } from "./common";

export function UsagePanel({ projectId }: { projectId: number }) {
  const { data: usage, error, loading } = useLoad(() => api.getUsage(projectId), [projectId]);
  if (loading) return <Loading />;
  if (!usage) return <ErrorMessage message={error} />;
  const { totals } = usage;

  return (
    <section className="card">
      <h2>Usage</h2>
      <p>
        {totals.runs} runs · {totals.model_calls} model calls · {totals.input_tokens.toLocaleString()} input tokens ·{" "}
        {totals.output_tokens.toLocaleString()} output tokens
      </p>
      {usage.runs.length > 0 ? (
        <table>
          <thead>
            <tr>
              <th>Run</th>
              <th>Status</th>
              <th>Model</th>
              <th>Calls</th>
              <th>Tokens (in / out)</th>
              <th>Model time</th>
              <th>Started</th>
              <th>By</th>
            </tr>
          </thead>
          <tbody>
            {usage.runs.map((r) => (
              <tr key={r.id}>
                <td>
                  #{r.id}
                  {r.version_id && (
                    <>
                      {" "}
                      <Link to={`/versions/${r.version_id}`}>draft</Link>
                    </>
                  )}
                </td>
                <td>
                  <Badge tone={STATUS_TONE[r.status]}>{r.status}</Badge>
                </td>
                <td>{r.model || "—"}</td>
                <td>{r.model_calls}</td>
                <td>
                  {r.input_tokens} / {r.output_tokens}
                </td>
                <td>{(r.duration_ms / 1000).toFixed(1)} s</td>
                <td>{formatDate(r.started_at)}</td>
                <td>{r.created_by?.username ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="muted">No runs yet.</p>
      )}
    </section>
  );
}
