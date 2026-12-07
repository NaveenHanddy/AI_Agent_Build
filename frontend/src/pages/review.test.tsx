import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Role } from "../api/types";
import { apiError, fakeApi, item, project, USER, version } from "../test/fakeApi";
import { renderApp } from "../test/render";

function routes(role: Role, extra: Record<string, unknown> = {}) {
  return { "GET /auth/me": USER, "GET /projects/7": project(role), "GET /versions/30": version(), ...extra };
}

describe("reviewing a version", () => {
  it("shows requirements grouped by type, with inferred ones marked", async () => {
    fakeApi(routes("viewer"));
    renderApp("/versions/30");

    const functional = (await screen.findByRole("heading", { name: "Functional requirements" })).closest("section")!;
    expect(within(functional).getByRole("article", { name: "FR-001 Log in" })).toBeInTheDocument();
    const pay = within(functional).getByRole("article", { name: "FR-002 Pay" });
    expect(within(pay).getByText("inferred (not stated)")).toBeInTheDocument();
    const nonFunctional = screen.getByRole("heading", { name: "Non-functional requirements" }).closest("section")!;
    expect(within(nonFunctional).getByRole("article", { name: "NFR-001 Fast pages" })).toBeInTheDocument();
  });

  it("does not let a viewer edit or approve", async () => {
    fakeApi(routes("viewer"));
    renderApp("/versions/30");

    await screen.findByRole("heading", { name: "Version 1" });
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve/ })).not.toBeInTheDocument();
  });

  it("does not let an editor approve", async () => {
    fakeApi(routes("editor"));
    renderApp("/versions/30");

    expect(await screen.findByRole("button", { name: "Edit" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve/ })).not.toBeInTheDocument();
  });

  it("edits a draft: changes, removals and new items are sent with codes and updated_at", async () => {
    const api = fakeApi(routes("editor", { "PATCH /versions/30": version({ updated_at: "2026-12-03T11:00:00.000Z" }) }));
    const { user } = renderApp("/versions/30");

    await user.click(await screen.findByRole("button", { name: "Edit" }));
    const first = screen.getByRole("group", { name: "FR-001" });
    const title = within(first).getByLabelText("Title");
    await user.clear(title);
    await user.type(title, "Log in securely");
    await user.click(screen.getByRole("button", { name: "Remove FR-002" }));
    await user.click(screen.getByRole("button", { name: "Add functional requirement" }));
    const added = screen.getByRole("group", { name: "New requirement" });
    await user.type(within(added).getByLabelText("Title"), "Search");
    await user.type(within(added).getByLabelText("Description"), "Customers search products.");
    await user.type(within(added).getByLabelText("Acceptance criteria (one per line)"), "Results appear\nEmpty search shows a hint");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByText("Changes saved.")).toBeInTheDocument();
    const body = api.find("PATCH", "/versions/30")[0].body as any;
    expect(body.updated_at).toBe("2026-12-03T10:00:00.123Z");
    expect(body.items.map((i: any) => [i.code, i.title, i.status])).toEqual([
      ["FR-001", "Log in securely", "active"],
      ["FR-002", "Pay", "removed"],
      ["NFR-001", "Fast pages", "active"],
      [undefined, "Search", "active"],
    ]);
    expect(body.items[3]).not.toHaveProperty("code");
    expect(body.items[3].acceptance_criteria).toEqual(["Results appear", "Empty search shows a hint"]);
    expect(body.content.assumptions).toEqual(["Cards only"]);
  });

  it("opens the new draft when an approved version is edited", async () => {
    const approved = version({ status: "approved", approval: { user: { id: 1, username: "olivia" }, decision: "approved", comment: "", created_at: "2026-12-03T12:00:00Z" } });
    const newDraft = version({ id: 31, number: 2, based_on_id: 30, changes: { based_on_number: 1, added: [], removed: [], changed: ["FR-001"] } });
    const api = fakeApi(routes("editor", {
      "GET /versions/30": approved,
      "PATCH /versions/30": () => ({ status: 201, body: newDraft }),
      "GET /versions/31": newDraft,
    }));
    const { user } = renderApp("/versions/30");

    await user.click(await screen.findByRole("button", { name: "Edit as new draft" }));
    expect(screen.getByText(/stays unchanged. Saving creates a new draft/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save as new draft" }));

    expect(await screen.findByRole("heading", { name: "Version 2" })).toBeInTheDocument();
    expect(screen.getByTestId("changes")).toHaveTextContent("1 changed (FR-001)");
    expect(api.find("PATCH", "/versions/30")).toHaveLength(1);
  });

  it("explains a conflicting edit", async () => {
    fakeApi(routes("editor", {
      "PATCH /versions/30": () => apiError(409, "conflict", "This version was changed by someone else. Reload it and try again."),
    }));
    const { user } = renderApp("/versions/30");

    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("changed by someone else");
  });

  it("shows validation problems from the server", async () => {
    fakeApi(routes("editor", {
      "PATCH /versions/30": () => apiError(422, "validation_error", "The version data is invalid. items.3: an active functional requirement needs at least one acceptance criterion"),
    }));
    const { user } = renderApp("/versions/30");

    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("needs at least one acceptance criterion");
  });

  it("clears a save error once the editor changes something", async () => {
    fakeApi(routes("editor", {
      "PATCH /versions/30": () => apiError(409, "conflict", "This version was changed by someone else. Reload it and try again."),
    }));
    const { user } = renderApp("/versions/30");
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await screen.findByRole("alert");

    await user.type(screen.getByLabelText("Overview"), "!");

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("lets the owner approve a draft with a comment", async () => {
    const approved = version({ status: "approved", approval: { user: { id: 1, username: "olivia" }, decision: "approved", comment: "Looks right.", created_at: "2026-12-03T12:00:00Z" } });
    const api = fakeApi(routes("owner", { "POST /versions/30/approve": approved }));
    const { user } = renderApp("/versions/30");

    await user.type(await screen.findByLabelText("Comment (optional)"), "Looks right.");
    await user.click(screen.getByRole("button", { name: "Approve version 1" }));

    expect(await screen.findByText(/Approved by olivia/)).toBeInTheDocument();
    expect(api.find("POST", "/versions/30/approve")[0].body).toEqual({ comment: "Looks right." });
    expect(screen.queryByRole("button", { name: "Approve version 1" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit as new draft" })).toBeInTheDocument();
  });

  it("shows nothing to edit in an archived project", async () => {
    fakeApi({ ...routes("owner"), "GET /projects/7": project("owner", { status: "archived" }) });
    renderApp("/versions/30");

    await screen.findByRole("heading", { name: "Version 1" });
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve/ })).not.toBeInTheDocument();
  });
});

describe("measurable NFR targets (task 15)", () => {
  const vague = () =>
    version({
      items: [
        item(),
        item({ code: "NFR-001", type: "non_functional", title: "Fast pages", acceptance_criteria: [], metric: "p95 page load time", target: "2", unit: "seconds" }),
        item({ code: "NFR-002", type: "non_functional", title: "Always up", acceptance_criteria: [] }),
      ],
    });

  it("shows targets, and marks NFRs that still need one", async () => {
    fakeApi(routes("viewer", { "GET /versions/30": vague() }));
    renderApp("/versions/30");

    const fast = await screen.findByRole("article", { name: "NFR-001 Fast pages" });
    expect(within(fast).getByText("p95 page load time: 2 seconds")).toBeInTheDocument();
    const up = screen.getByRole("article", { name: "NFR-002 Always up" });
    expect(within(up).getByText("needs a measurable target")).toBeInTheDocument();
  });

  it("blocks approval until every NFR has a target, naming the codes", async () => {
    const api = fakeApi(routes("owner", { "GET /versions/30": vague() }));
    renderApp("/versions/30");

    const button = await screen.findByRole("button", { name: "Approve version 1" });
    expect(button).toBeDisabled();
    expect(screen.getByText(/need a measurable target before approval: NFR-002\./)).toBeInTheDocument();
    expect(api.find("POST", "/versions/30/approve")).toHaveLength(0);
  });

  it("edits metric, target and unit of an NFR", async () => {
    const api = fakeApi(routes("editor", { "GET /versions/30": vague(), "PATCH /versions/30": vague() }));
    const { user } = renderApp("/versions/30");

    await user.click(await screen.findByRole("button", { name: "Edit" }));
    const up = screen.getByRole("group", { name: "NFR-002" });
    await user.type(within(up).getByLabelText("Metric"), "monthly availability");
    await user.type(within(up).getByLabelText("Target"), "99.9");
    await user.type(within(up).getByLabelText("Unit"), "%");
    expect(within(screen.getByRole("group", { name: "FR-001" })).queryByLabelText("Metric")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByText("Changes saved.")).toBeInTheDocument();
    const body = api.find("PATCH", "/versions/30")[0].body as any;
    expect(body.items[2]).toMatchObject({ code: "NFR-002", metric: "monthly availability", target: "99.9", unit: "%" });
  });
});
