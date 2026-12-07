import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Role } from "../api/types";
import { apiError, fakeApi, project, USER } from "../test/fakeApi";
import { renderApp } from "../test/render";

const EMPTY_USAGE = { totals: { runs: 0, model_calls: 0, input_tokens: 0, output_tokens: 0, duration_ms: 0 }, runs: [] };

function projectRoutes(role: Role, extra: Record<string, unknown> = {}) {
  return {
    "GET /auth/me": USER,
    "GET /projects/7": project(role),
    "GET /projects/7/usage": EMPTY_USAGE,
    "GET /projects/7/versions": [],
    "GET /projects/7/members": [
      { user: { id: 1, username: "olivia" }, role: "owner", created_at: "2026-12-01T00:00:00Z" },
      { user: { id: 2, username: "eddie" }, role: "editor", created_at: "2026-12-01T00:00:00Z" },
    ],
    ...extra,
  };
}

describe("projects", () => {
  it("lists projects and filters by status", async () => {
    const api = fakeApi({
      "GET /auth/me": USER,
      "GET /projects?status=active": [project("editor")],
      "GET /projects?status=archived": [project("owner", { id: 8, name: "Old shop", status: "archived" })],
    });
    const { user } = renderApp("/projects");

    const row = (await screen.findByRole("link", { name: "Shop" })).closest("tr")!;
    expect(within(row).getByText("editor")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Show"), "archived");
    expect(await screen.findByRole("link", { name: "Old shop" })).toBeInTheDocument();
    expect(api.find("GET", "/projects?status=archived")).toHaveLength(1);
  });

  it("creates a project and opens it", async () => {
    const api = fakeApi({
      ...projectRoutes("owner"),
      "GET /projects?status=active": [],
      "POST /projects": () => ({ status: 201, body: project() }),
    });
    const { user } = renderApp("/projects");

    await user.type(await screen.findByLabelText("Name"), "Shop");
    await user.type(screen.getByLabelText("Description"), "A made-up shop");
    await user.click(screen.getByRole("button", { name: "Create project" }));

    expect(await screen.findByRole("heading", { name: "Shop" })).toBeInTheDocument();
    expect(api.find("POST", "/projects")[0].body).toEqual({ name: "Shop", description: "A made-up shop" });
  });

  it("clears a create error when the name is edited", async () => {
    fakeApi({
      ...projectRoutes("owner"),
      "GET /projects?status=active": [],
      "POST /projects": () => apiError(422, "validation_error", "Name must not be blank."),
    });
    const { user } = renderApp("/projects");
    await user.type(await screen.findByLabelText("Name"), " ");
    await user.click(screen.getByRole("button", { name: "Create project" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Name must not be blank.");

    await user.type(screen.getByLabelText("Name"), "Shop");

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows a viewer no editing controls", async () => {
    fakeApi(projectRoutes("viewer"));
    const { user } = renderApp("/projects/7");

    expect(await screen.findByText("Your role: viewer")).toBeInTheDocument();
    expect(screen.queryByLabelText("Requirements")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Analyse latest text" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Members" }));
    await screen.findByText("eddie");
    expect(screen.queryByRole("button", { name: "Add member" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Settings" }));
    expect(screen.queryByRole("button", { name: "Save changes" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Archive project" })).not.toBeInTheDocument();
  });

  it("lets an editor edit details but not archive or manage members", async () => {
    const api = fakeApi({ ...projectRoutes("editor"), "PATCH /projects/7": project("editor", { name: "Shop v2" }) });
    const { user } = renderApp("/projects/7?tab=settings");

    const name = await screen.findByLabelText("Name");
    await user.clear(name);
    await user.type(name, "Shop v2");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(api.find("PATCH", "/projects/7")[0].body).toEqual({ name: "Shop v2", description: "A made-up shop" });
    expect(screen.queryByRole("button", { name: "Archive project" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Members" }));
    await screen.findByText("eddie");
    expect(screen.queryByRole("button", { name: "Add member" })).not.toBeInTheDocument();
  });

  it("lets the owner archive the project", async () => {
    const api = fakeApi({
      ...projectRoutes("owner"),
      "PATCH /projects/7": project("owner", { status: "archived" }),
    });
    const { user } = renderApp("/projects/7?tab=settings");

    await user.click(await screen.findByRole("button", { name: "Archive project" }));

    expect(await screen.findByText(/This project is archived/)).toBeInTheDocument();
    expect(api.find("PATCH", "/projects/7")[0].body).toEqual({ status: "archived" });
  });

  it("lets the owner add, change and remove members", async () => {
    const api = fakeApi({
      ...projectRoutes("owner"),
      "POST /projects/7/members": () => ({ status: 201, body: {} }),
      "PATCH /projects/7/members/2": {},
      "DELETE /projects/7/members/2": () => ({ status: 204 }),
    });
    const { user } = renderApp("/projects/7?tab=members");

    await user.type(await screen.findByLabelText("Username"), "vera");
    await user.click(screen.getByRole("button", { name: "Add member" }));
    await user.selectOptions(screen.getByLabelText("Role of eddie"), "viewer");
    await user.click(screen.getByRole("button", { name: "Remove eddie" }));

    expect(api.find("POST", "/projects/7/members")[0].body).toEqual({ username: "vera", role: "viewer" });
    expect(api.find("PATCH", "/projects/7/members/2")[0].body).toEqual({ role: "viewer" });
    expect(api.find("DELETE", "/projects/7/members/2")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Remove olivia" })).not.toBeInTheDocument();
  });

  it("shows usage totals and runs", async () => {
    fakeApi({
      ...projectRoutes("viewer"),
      "GET /projects/7/usage": {
        totals: { runs: 1, model_calls: 2, input_tokens: 1500, output_tokens: 300, duration_ms: 4200 },
        runs: [
          {
            id: 11, status: "succeeded", version_id: 30, model: "openai/gpt-test", prompt_version: "v1",
            created_by: { id: 1, username: "olivia" }, created_at: "2026-12-03T10:00:00Z",
            started_at: "2026-12-03T10:00:00Z", finished_at: "2026-12-03T10:00:05Z",
            model_calls: 2, input_tokens: 1500, output_tokens: 300, duration_ms: 4200,
          },
        ],
      },
      "GET /analyses/11": { id: 11, status: "succeeded", step: "save", error: "", version_id: 30, model_calls: 2, input_tokens: 1500, output_tokens: 300 },
    });
    renderApp("/projects/7?tab=usage");

    expect(await screen.findByText(/1 runs · 2 model calls/)).toBeInTheDocument();
    expect(screen.getByText("openai/gpt-test")).toBeInTheDocument();
    expect(screen.getByText("1500 / 300")).toBeInTheDocument();
  });
});
