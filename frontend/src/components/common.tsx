import type { ReactNode } from "react";

export function ErrorMessage({ message }: { message: string | null | undefined }) {
  if (!message) return null;
  return (
    <p className="error" role="alert">
      {message}
    </p>
  );
}

/**
 * The error line of a form or panel. Its space is always kept, so a message appearing or
 * going away doesn't move the fields and buttons around it. Use ErrorMessage only where the
 * error replaces the whole view (a page that failed to load).
 */
export function FormError({ message }: { message: string | null | undefined }) {
  return (
    <div className="form-error">
      {message && (
        <p className="error" role="alert">
          {message}
        </p>
      )}
    </div>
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
