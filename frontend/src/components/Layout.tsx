import { Link, Navigate, Outlet, useLocation } from "react-router";

import { useAuth } from "../auth/AuthContext";
import { Loading } from "./common";

/** Pages behind login: redirect to /login when there is no session. */
export function RequireAuth() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <Loading />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <Layout />;
}

function Layout() {
  const { user, logout } = useAuth();
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/projects" className="brand">
          AI Software Development Platform
        </Link>
        <span className="spacer" />
        <span className="muted">Signed in as {user?.username}</span>
        <button type="button" className="link-button" onClick={() => void logout()}>
          Log out
        </button>
      </header>
      <main className="content">
        <Outlet />
      </main>
    </div>
  );
}
