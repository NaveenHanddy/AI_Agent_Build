import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ContextEntry } from "../api/types";
import { apiError, fakeApi, project, USER } from "../test/fakeApi";
import { renderApp } from "../test/render";

function entry(overrides: Partial<ContextEntry> = {}): ContextEntry {
  return {
    id: 1, project_id: 7, kind: "standard", title: "Naming", content: "Use snake_case.", active: true,
    source_requirement_version_id: null, created_by: { id: 2, username: "eddie" },
    created_at: "2026-12-03T10:00:00Z", updated_at: "2026-12-03T10:00:00Z", ...overrides,
  };
}

const REQUIREMENTS = entry({
  id: 2, kind: "requirements", title: "Approved requirements v1", content: "Overview: A shop.\n- FR-001 (must): Log in",
  source_requirement_version_id: 30,
});

describe("project context", () => {
  it("lists entries and lets an editor add, edit and deactivate one", async () => {
    let entries = [REQUIREMENTS];
    const api = fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("editor"),
      "GET /projects/7/context": () => ({ body: entries }),
      "POST /projects/7/context": (body: { kind: "standard"; title: string; content: string }) => {
        entries = [...entries, entry({ id: 3, ...body })];
        return { status: 201, body: entries[1] };
      },
      "PATCH /context/3": (body: Partial<ContextEntry>) => {
        entries = [REQUIREMENTS, { ...entries[1], ...body }];
        return { body: entries[1] };
      },
      "DELETE /context/3": () => {
        entries = [REQUIREMENTS];
        return { body: entry({ id: 3, active: false }) };
      },
    });
    const { user } = renderApp("/projects/7?tab=context");

    const requirements = await screen.findByRole("article", { name: "Approved requirements v1" });
    expect(within(requirements).getByText("Approved requirements")).toBeInTheDocument();
    expect(within(requirements).getByRole("link", { name: "From the approved version" })).toHaveAttribute("href", "/versions/30");

    await user.selectOptions(screen.getByLabelText("Kind"), "technology");
    await user.type(screen.getByLabelText("Title"), "Backend");
    await user.type(screen.getByLabelText("Content"), "Django and PostgreSQL.");
    await user.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByRole("article", { name: "Backend" })).toBeInTheDocument();
    expect(api.find("POST", "/projects/7/context")[0].body).toEqual({
      kind: "technology", title: "Backend", content: "Django and PostgreSQL.",
    });

    await user.click(screen.getByRole("button", { name: "Edit Backend" }));
    const form = screen.getByRole("article", { name: "Backend" });
    const content = within(form).getByLabelText("Content");
    await user.clear(content);
    await user.type(content, "Django 5.");
    await user.click(within(form).getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Django 5.")).toBeInTheDocument();
    expect(api.find("PATCH", "/context/3")[0].body).toEqual({ title: "Backend", content: "Django 5." });

    await user.click(screen.getByRole("button", { name: "Deactivate Backend" }));
    expect(await screen.findByRole("article", { name: "Approved requirements v1" })).toBeInTheDocument();
    expect(screen.queryByRole("article", { name: "Backend" })).toBeNull();
  });

  it("clears an error when the editor is closed or a field is edited", async () => {
    fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("editor"),
      "GET /projects/7/context": [entry()],
      "PATCH /context/1": () => apiError(422, "validation_error", "Title must not be blank."),
      "POST /projects/7/context": () => apiError(422, "validation_error", "Content is too long."),
    });
    const { user } = renderApp("/projects/7?tab=context");

    await user.click(await screen.findByRole("button", { name: "Edit Naming" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Title must not be blank.");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    await user.type(screen.getByLabelText("Title"), "Backend");
    await user.type(screen.getByLabelText("Content"), "Django.");
    await user.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Content is too long.");
    await user.type(screen.getByLabelText("Content"), "!");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("is read-only for viewers and shows entry text as plain text", async () => {
    fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("viewer"),
      "GET /projects/7/context": [entry({ title: "Rule", content: "<img src=x onerror=alert(1)>" })],
    });
    renderApp("/projects/7?tab=context");

    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit Rule" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Add context" })).toBeNull();
  });
});
