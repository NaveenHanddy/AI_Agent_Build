import { Link, useParams, useSearchParams } from "react-router";

import { api } from "../api/endpoints";
import { AnalysisPanel } from "../components/AnalysisPanel";
import { Badge, ErrorMessage, Loading, STATUS_TONE } from "../components/common";
import { MembersPanel } from "../components/MembersPanel";
import { ProjectSettings } from "../components/ProjectSettings";
import { UsagePanel } from "../components/UsagePanel";
import { VersionHistory } from "../components/VersionHistory";
import { useLoad } from "../hooks/useLoad";

const TABS = [
  ["requirements", "Requirements"],
  ["versions", "Versions"],
  ["members", "Members"],
  ["usage", "Usage"],
  ["settings", "Settings"],
] as const;
type Tab = (typeof TABS)[number][0];

export function ProjectPage() {
  const projectId = Number(useParams().projectId);
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find(([key]) => key === params.get("tab"))?.[0] ?? "requirements") as Tab;
  const { data: project, error, loading, setData } = useLoad(() => api.getProject(projectId), [projectId]);

  if (loading) return <Loading />;
  if (!project) return <ErrorMessage message={error ?? "Project not found."} />;

  return (
    <>
      <p>
        <Link to="/projects">← Projects</Link>
      </p>
      <div className="row">
        <h1>{project.name}</h1>
        <Badge tone={STATUS_TONE[project.status]}>{project.status}</Badge>
        <span className="muted">Your role: {project.role}</span>
      </div>
      {project.description && <p className="pre-line">{project.description}</p>}
      {project.status === "archived" && (
        <p className="notice">This project is archived and read-only. The owner can restore it in Settings.</p>
      )}

      <nav className="tabs" role="tablist">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setParams({ tab: key })}>
            {label}
          </button>
        ))}
      </nav>

      {tab === "requirements" && <AnalysisPanel project={project} />}
      {tab === "versions" && <VersionHistory projectId={project.id} />}
      {tab === "members" && <MembersPanel project={project} />}
      {tab === "usage" && <UsagePanel projectId={project.id} />}
      {tab === "settings" && <ProjectSettings project={project} onSaved={setData} />}
    </>
  );
}
