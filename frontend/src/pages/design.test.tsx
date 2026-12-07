import { screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Design, DesignSummary, VersionSummary, Workflow, WorkflowTask } from "../api/types";
import { apiError, fakeApi, project, USER } from "../test/fakeApi";
import { renderApp } from "../test/render";

// Mermaid needs a real layout engine; jsdom has none. The fake records how it was set up.
const mermaid = vi.hoisted(() => ({
  initialize: vi.fn(),
  render: vi.fn(async (_id: string, code: string) => {
    if (code.includes("broken")) throw new Error("Parse error");
    return { svg: `<svg><text>${code.length}</text></svg>` };
  }),
}));
vi.mock("mermaid", () => ({ default: mermaid }));

const EDDIE = { id: 2, username: "eddie" };

function task(key: string, overrides: Partial<WorkflowTask> = {}): WorkflowTask {
  return {
    key, kind: key.endsWith("_approval") ? "approval_gate" : "agent", agent: "", depends_on: [], status: "blocked",
    attempts: 0, max_attempts: 2, error: "", output: {}, execution: null, ...overrides,
  };
}

function workflow(overrides: Partial<Workflow> = {}): Workflow {
  return {
    id: 5, project_id: 7, template: "design", status: "waiting_approval", input: { requirement_version_id: 30 }, error: "",
    created_by: EDDIE, created_at: "2026-12-05T10:00:00Z", started_at: "2026-12-05T10:00:00Z", finished_at: null,
    tasks: [
      task("architecture", { status: "succeeded", attempts: 1, output: { design_version_id: 40 } }),
      task("architecture_approval", { status: "waiting_approval", depends_on: ["architecture"] }),
      task("database", { depends_on: ["architecture_approval"] }),
      task("database_approval", { depends_on: ["database"] }),
    ],
    ...overrides,
  };
}

const ARCHITECTURE = {
  overview: "A shop <script>alert(1)</script>",
  high_level: "Web app, API and database.",
  technology_stack: [{ layer: "backend", choice: "Django", alternatives: ["Rails"], reason: "Team knows it.", source: "context" }],
  components: [
    { id: "CMP-001", name: "Web app", type: "frontend", responsibility: "Pages.", interfaces: [], requirement_codes: ["FR-001"] },
    { id: "CMP-002", name: "API", type: "backend", responsibility: "Business logic.", interfaces: ["REST"], requirement_codes: ["FR-002"] },
  ],
  integrations: [],
  infrastructure: [],
  low_level: [{ component: "API", details: "Django Ninja routers." }],
  diagrams: [{ title: "Components", kind: "component", mermaid: "flowchart LR\n  A[Web app] --> B[API]" }],
  decisions: [{ id: "DEC-001", title: "Monolith", decision: "One Django app.", reason: "Small team.", alternatives: ["Services"] }],
  uncovered_requirements: [],
  open_questions: [],
};

const DATABASE = {
  overview: "Orders and users.",
  entities: [{ id: "ENT-001", name: "Customer", description: "Who buys.", requirement_codes: ["FR-001"] }],
  tables: [
    {
      id: "TBL-001", name: "customers", entity: "Customer", description: "", requirement_codes: ["FR-001"],
      columns: [
        { name: "id", type: "bigint", nullable: false, default: "", unique: false, description: "" },
        { name: "email", type: "text", nullable: false, default: "", unique: true, description: "Login." },
      ],
      primary_key: ["id"], foreign_keys: [], indexes: [], checks: [{ name: "customers_email_set", expression: "email <> ''" }],
    },
  ],
  relationships: [],
  er_diagram: "erDiagram\n  CUSTOMER ||--o{ ORDER : places",
  uncovered_requirements: [{ code: "FR-003", reason: "Search uses an external index." }],
  open_questions: [],
};

function design(overrides: Partial<Design> = {}): Design {
  return {
    id: 40, project_id: 7, kind: "architecture", number: 1, status: "draft", requirement_version_id: 30,
    requirement_version_number: 1, architecture_version_id: null, based_on_id: null, execution_id: 9, stale_sections: [],
    created_by: EDDIE, created_at: "2026-12-05T10:01:00Z", updated_at: "2026-12-05T10:01:00Z",
    content: ARCHITECTURE, latest_decision: null, can_approve: true, approve_blocked_reason: null,
    prompt_version: "architecture-design-v1", model: "gpt-test", ...overrides,
  };
}

function summary(d: Design): DesignSummary {
  const { content: _c, latest_decision: _l, can_approve: _a, approve_blocked_reason: _b, prompt_version: _p, model: _m, ...rest } = d;
  return rest;
}

const APPROVED_V1: VersionSummary = {
  id: 30, project_id: 7, number: 1, status: "approved", source_input_id: 1, based_on_id: null, approval: null, item_count: 4,
  created_by: { id: 1, username: "olivia" }, created_at: "2026-12-04T10:00:00Z", updated_at: "2026-12-04T10:00:00Z",
};

beforeEach(() => {
  mermaid.initialize.mockClear();
  mermaid.render.mockClear();
});

describe("design tab", () => {
  it("shows workflow progress with a link to the design waiting for approval", async () => {
    fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("viewer"),
      "GET /projects/7/workflows": [workflow()],
      "GET /projects/7/designs": [summary(design())],
      "GET /projects/7/versions": [APPROVED_V1],
      "GET /projects/7/approvals": [
        { id: 1, kind: "requirement", decision: "approved", comment: "Good", user: { id: 1, username: "olivia" },
          created_at: "2026-12-04T11:00:00Z", subject_type: "requirement_version", subject_id: 30, subject_number: 1 },
      ],
    });
    renderApp("/projects/7?tab=design");

    const progress = await screen.findByRole("region", { name: "Workflow progress" });
    expect(within(progress).getAllByText("waiting approval")).toHaveLength(2); // The run and its gate.
    const steps = within(progress).getAllByRole("listitem");
    expect(steps.map((s) => s.querySelector("strong")?.textContent)).toEqual([
      "Architecture design", "Architecture approval", "Database design", "Database approval",
    ]);
    expect(within(progress).getByRole("link", { name: "Review and decide" })).toHaveAttribute("href", "/designs/40");
    expect(screen.queryByRole("button", { name: "Cancel" })).not.toBeInTheDocument(); // Viewers can't act.
    expect(within(screen.getByRole("list", { name: "Architecture versions" })).getByRole("link")).toHaveAttribute("href", "/designs/40");
    expect(within(screen.getByRole("list", { name: "Approval history" })).getByText(/requirement v1 by olivia/)).toBeInTheDocument();
  });

  it("starts the design workflow from the latest approved requirements", async () => {
    let workflows: Workflow[] = [];
    const api = fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("editor"),
      "GET /projects/7/workflows": () => ({ body: workflows }),
      "GET /projects/7/designs": [],
      "GET /projects/7/versions": [{ ...APPROVED_V1, id: 29, number: 0 }, APPROVED_V1],
      "GET /projects/7/approvals": [],
      "POST /projects/7/workflows": () => {
        workflows = [workflow({ status: "running", tasks: [task("architecture", { status: "running" })] })];
        return { status: 202, body: workflows[0] };
      },
    });
    const { user } = renderApp("/projects/7?tab=design");

    await user.click(await screen.findByRole("button", { name: "Start design" }));
    expect(api.find("POST", "/projects/7/workflows")[0].body).toEqual({ template: "design", requirement_version_id: 30 });
    expect(await screen.findByRole("button", { name: "Cancel" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start design" })).not.toBeInTheDocument();
  });

  it("offers a change request when an approved design is out of date", async () => {
    const stale = design({
      status: "approved",
      stale_sections: [{ section: "CMP-002", reason: "API: requirements changed or removed (FR-002).", requirement_codes: ["FR-002"] }],
    });
    const api = fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("editor"),
      "GET /projects/7/workflows": [workflow({ status: "succeeded" })],
      "GET /projects/7/designs": [summary(stale)],
      "GET /projects/7/versions": [APPROVED_V1],
      "GET /projects/7/approvals": [],
      "POST /projects/7/workflows": () => apiError(409, "conflict", "This project already has a workflow in progress."),
    });
    const { user } = renderApp("/projects/7?tab=design");

    expect(await screen.findByText(/architecture v1 \(1 out of date\)/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Update designs" }));
    expect(api.find("POST", "/projects/7/workflows")[0].body).toEqual({ template: "design_update", requirement_version_id: 30 });
    expect(await screen.findByText("This project already has a workflow in progress.")).toBeInTheDocument();
  });

  it("resumes a failed workflow", async () => {
    const failed = workflow({ status: "failed", error: "The model timed out twice.",
      tasks: [task("architecture", { status: "failed", attempts: 2, error: "The model timed out." })] });
    const api = fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("owner"),
      "GET /projects/7/workflows": [failed],
      "GET /projects/7/designs": [],
      "GET /projects/7/versions": [APPROVED_V1],
      "GET /projects/7/approvals": [],
      "POST /workflows/5/resume": { status: 202, body: workflow({ status: "running" }) },
    });
    const { user } = renderApp("/projects/7?tab=design");

    expect(await screen.findByText("The model timed out twice.")).toBeInTheDocument();
    expect(screen.getByText(/attempt 2 of 2/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Resume" }));
    expect(api.find("POST", "/workflows/5/resume")).toHaveLength(1);
  });
});

describe("design page", () => {
  it("shows an architecture with its diagram drawn by Mermaid in strict mode, and model text as text", async () => {
    fakeApi({ "GET /auth/me": USER, "GET /projects/7": project("viewer"), "GET /designs/40": design() });
    renderApp("/designs/40");

    expect(await screen.findByRole("heading", { name: "Architecture v1" })).toBeInTheDocument();
    expect(screen.getByText("A shop <script>alert(1)</script>")).toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
    const api = screen.getByRole("article", { name: "API" });
    expect(within(api).getByText("Django Ninja routers.")).toBeInTheDocument();
    expect(within(api).getByText(/FR-002/)).toBeInTheDocument();

    const diagram = await screen.findByRole("img", { name: "Components (components)" });
    expect(diagram.getAttribute("src")).toMatch(/^data:image\/svg\+xml/);
    expect(mermaid.initialize).toHaveBeenCalledWith(expect.objectContaining({ securityLevel: "strict", startOnLoad: false }));
    expect(screen.queryByRole("button", { name: /Approve/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
  });

  it("falls back to the source when a diagram can't be drawn", async () => {
    const content = { ...ARCHITECTURE, diagrams: [{ title: "Flow", kind: "data_flow", mermaid: "flowchart broken" }] };
    fakeApi({ "GET /auth/me": USER, "GET /projects/7": project("viewer"), "GET /designs/40": design({ content }) });
    renderApp("/designs/40");

    expect(await screen.findByText("This diagram could not be drawn. Its source is below.")).toBeInTheDocument();
    expect(screen.getByText("flowchart broken")).toBeInTheDocument();
  });

  it("marks out-of-date sections", async () => {
    fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("viewer"),
      "GET /designs/40": design({
        status: "approved",
        stale_sections: [
          { section: "CMP-002", reason: "API: requirements changed or removed (FR-002).", requirement_codes: ["FR-002"] },
          { section: "document", scope: "additions", reason: "New requirements to design: FR-003.", requirement_codes: ["FR-003"] },
        ],
      }),
    });
    renderApp("/designs/40");

    const notice = await screen.findByRole("status", { name: "Out of date" });
    expect(within(notice).getByText("CMP-002: API: requirements changed or removed (FR-002).")).toBeInTheDocument();
    expect(within(notice).getByText("New requirements to design: FR-003.")).toBeInTheDocument();
    expect(within(screen.getByRole("article", { name: "API" })).getByText("out of date")).toBeInTheDocument();
    expect(within(screen.getByRole("article", { name: "Web app" })).queryByText("out of date")).not.toBeInTheDocument();
  });

  it("lets the owner approve or reject a draft", async () => {
    const api = fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("owner"),
      "GET /designs/40": design(),
      "POST /designs/40/approve": design({
        status: "approved", can_approve: false,
        latest_decision: { user: { id: 1, username: "olivia" }, decision: "approved", comment: "Ship it", created_at: "2026-12-05T11:00:00Z" },
      }),
    });
    const { user } = renderApp("/designs/40");

    await user.type(await screen.findByLabelText("Comment (optional)"), "Ship it");
    await user.click(screen.getByRole("button", { name: "Approve version 1" }));
    expect(api.find("POST", "/designs/40/approve")[0].body).toEqual({ comment: "Ship it" });
    expect(await screen.findByText(/Approved by olivia/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reject" })).not.toBeInTheDocument();
  });

  it("says why a draft can't be approved and still allows rejection", async () => {
    const api = fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("owner"),
      "GET /designs/40": design({ can_approve: false, approve_blocked_reason: "Requirements v2 was approved after this design was made." }),
      "POST /designs/40/reject": design({
        latest_decision: { user: { id: 1, username: "olivia" }, decision: "rejected", comment: "", created_at: "2026-12-05T11:00:00Z" },
      }),
    });
    const { user } = renderApp("/designs/40");

    expect(await screen.findByText("Requirements v2 was approved after this design was made.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve version 1" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Reject" }));
    expect(api.find("POST", "/designs/40/reject")).toHaveLength(1);
    expect(await screen.findByText(/Rejected by olivia/)).toBeInTheDocument();
  });

  it("edits an approved design as JSON, making a new draft", async () => {
    const approved = design({ status: "approved" });
    const api = fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("editor"),
      "GET /designs/40": approved,
      "PATCH /designs/40": (body: { content: typeof ARCHITECTURE }) => ({
        status: 201, body: design({ id: 41, number: 2, based_on_id: 40, content: body.content }),
      }),
      "GET /designs/41": design({ id: 41, number: 2, based_on_id: 40 }),
    });
    const { user } = renderApp("/designs/40");

    await user.click(await screen.findByRole("button", { name: "Edit as new draft" }));
    const editor = screen.getByLabelText("Design (JSON)");
    await user.clear(editor);
    await user.click(editor);
    await user.paste("{ not json");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText("This is not valid JSON.")).toBeInTheDocument();
    expect(api.find("PATCH", "/designs/40")).toHaveLength(0);

    await user.clear(editor);
    await user.paste(JSON.stringify({ ...ARCHITECTURE, overview: "A better shop." }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(api.find("PATCH", "/designs/40")[0].body).toEqual({
      content: { ...ARCHITECTURE, overview: "A better shop." }, updated_at: approved.updated_at,
    });
    expect(await screen.findByRole("heading", { name: "Architecture v2" })).toBeInTheDocument();
    expect(screen.getByText("Saved as new draft version 2.")).toBeInTheDocument();
  });

  it("shows the validation error when an edit is refused", async () => {
    fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("editor"),
      "GET /designs/40": design(),
      "PATCH /designs/40": () => apiError(422, "invalid_design", "components: Web app traces to FR-099, which is not a requirement."),
    });
    const { user } = renderApp("/designs/40");

    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("components: Web app traces to FR-099, which is not a requirement.")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Design (JSON)"), " ");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows a database design with its tables, ER diagram and SQL download", async () => {
    fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("viewer"),
      "GET /designs/50": design({ id: 50, kind: "database", content: DATABASE, architecture_version_id: 40 }),
    });
    renderApp("/designs/50");

    expect(await screen.findByRole("heading", { name: "Database design v1" })).toBeInTheDocument();
    const table = screen.getByRole("article", { name: "customers" });
    expect(within(table).getByRole("cell", { name: /email/ })).toHaveTextContent("unique");
    expect(within(table).getByText("email <> ''")).toBeInTheDocument();
    expect(screen.getByText("FR-003")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download SQL script" })).toHaveAttribute("href", "/api/designs/50/sql");
    expect(screen.getByRole("link", { name: "this architecture" })).toHaveAttribute("href", "/designs/40");
    await waitFor(() => expect(mermaid.render).toHaveBeenCalledWith(expect.any(String), DATABASE.er_diagram));
  });
});
