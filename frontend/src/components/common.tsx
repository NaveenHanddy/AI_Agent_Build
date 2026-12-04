import type { ReactNode } from "react";

export function ErrorMessage({ message }: { message: string | null | undefined }) {
  if (!message) return null;
  return (
    <p className="error" role="alert">
      {message}
    </p>
  );
}

export function Loading() {
  return <p className="muted">Loading…</p>;
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "good" | "warn" | "bad" | "info" }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  return new Date(value).toLocaleString();
}

export const STATUS_TONE: Record<string, "neutral" | "good" | "warn" | "bad" | "info"> = {
  pending: "info",
  running: "info",
  succeeded: "good",
  failed: "bad",
  cancelled: "warn",
  interrupted: "warn",
  draft: "info",
  approved: "good",
  active: "good",
  archived: "neutral",
  removed: "bad",
};
