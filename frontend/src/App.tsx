import { Navigate, Route, Routes } from "react-router";

import { RequireAuth } from "./components/Layout";
import { DesignPage } from "./pages/DesignPage";
import { LoginPage } from "./pages/LoginPage";
import { ProjectPage } from "./pages/ProjectPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { VersionPage } from "./pages/VersionPage";

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth />}>
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/projects/:projectId" element={<ProjectPage />} />
        <Route path="/versions/:versionId" element={<VersionPage />} />
        <Route path="/designs/:designId" element={<DesignPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/projects" replace />} />
    </Routes>
  );
}
