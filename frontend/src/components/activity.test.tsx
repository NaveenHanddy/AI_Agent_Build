import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, project, USER } from "../test/fakeApi";
import { renderApp } from "../test/render";

const EMPTY_USAGE = { totals: { runs: 0, model_calls: 0, input_tokens: 0, output_tokens: 0, duration_ms: 0 }, runs: [] };

function entry(id: number, action: string, details: Record<string, unknown> = {}, username: string | null = "olivia") {
  return { id, action, details, user: username ? { id: 1, username } : null, created_at: "2026-12-03T10:00:00Z" };
}

describe("activity log", () => {
  it("is shown to the owner, newest first, with older pages on request", async () => {
    const api = fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("owner"),
      "GET /projects/7/audit": {
        entries: [entry(9, "version.approved", { version_id: 30, number: 1 }), entry(8, "analysis.succeeded", { run_id: 11 }, null)],
        next_before: 8,
      },
      "GET /projects/7/audit?before=8": { entries: [entry(2, "project.updated", { fields: ["description", "name"] })], next_before: null },
    });
    const { user } = renderApp("/projects/7?tab=activity");

    expect(await screen.findByText("approved a version")).toBeInTheDocument();
    expect(screen.getByText("version id: 30 · number: 1")).toBeInTheDocument();
    expect(screen.getByText("system")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Show older" }));
    expect(await screen.findByText("fields: description, name")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show older" })).not.toBeInTheDocument();
    expect(api.find("GET", "/projects/7/audit?before=8")).toHaveLength(1);
  });

  it("names design and workflow events", async () => {
    fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("owner"),
      "GET /projects/7/audit": {
        entries: [
          entry(12, "workflow.gate_approved", { workflow_id: 5, task: "architecture_approval" }),
          entry(11, "design.approved", { design_id: 40, kind: "architecture", number: 1 }),
          entry(10, "workflow.started", { workflow_id: 5, template: "design", requirement_version_id: 30 }),
        ],
        next_before: null,
      },
    });
    renderApp("/projects/7?tab=activity");

    expect(await screen.findByText("approved a workflow step")).toBeInTheDocument();
    expect(screen.getByText("approved a design")).toBeInTheDocument();
    expect(screen.getByText("started a design workflow")).toBeInTheDocument();
  });

  it("is hidden from editors and viewers", async () => {
    for (const role of ["editor", "viewer"] as const) {
      const api = fakeApi({
        "GET /auth/me": USER,
        "GET /projects/7": project(role),
        "GET /projects/7/usage": EMPTY_USAGE,
        "GET /projects/7/versions": [],
      });
      const { unmount } = renderApp("/projects/7?tab=activity");

      expect(await screen.findByText(`Your role: ${role}`)).toBeInTheDocument();
      expect(screen.queryByRole("tab", { name: "Activity" })).not.toBeInTheDocument();
      expect(screen.getByRole("tab", { name: "Requirements" })).toHaveAttribute("aria-selected", "true");
      expect(api.calls.some((c) => c.path.includes("/audit"))).toBe(false);
      unmount();
    }
  });
});
