import { act, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Analysis } from "../api/types";
import { apiError, fakeApi, project, USER, version } from "../test/fakeApi";
import { renderApp } from "../test/render";

const EMPTY_USAGE = { totals: { runs: 0, model_calls: 0, input_tokens: 0, output_tokens: 0, duration_ms: 0 }, runs: [] };

function run(overrides: Partial<Analysis> = {}): Analysis {
  return {
    id: 11, project_id: 7, status: "pending", step: "", error: "", source_input_id: 5, version_id: null,
    reused_from_run_id: null, input_hash: "",
    model: "", prompt_version: "", created_by: { id: 1, username: "olivia" }, created_at: "2026-12-03T10:00:00Z",
    started_at: null, finished_at: null, model_calls: 0, input_tokens: 0, output_tokens: 0, ...overrides,
  };
}

const base = {
  "GET /auth/me": USER,
  "GET /projects/7": project("editor"),
  "GET /projects/7/usage": EMPTY_USAGE,
  "GET /projects/7/versions": [],
  "GET /projects/7/requirement-files": [],
};

async function poll() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(2000);
  });
}

describe("requirements and analysis", () => {
  it("saves requirement text", async () => {
    const api = fakeApi({
      ...base,
      "POST /projects/7/requirements": () => ({ status: 201, body: { id: 5, project_id: 7, text: "x", created_by: USER, created_at: "" } }),
    });
    const { user } = renderApp("/projects/7");

    await user.type(await screen.findByLabelText("Requirements"), "Made-up shop: customers log in.");
    await user.click(screen.getByRole("button", { name: "Save text" }));

    expect(await screen.findByText(/Saved requirement text #5/)).toBeInTheDocument();
    expect(api.find("POST", "/projects/7/requirements")[0].body).toEqual({ text: "Made-up shop: customers log in." });
  });

  it("starts an analysis and polls until the draft is ready", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const statuses = [run({ status: "running", step: "analyze" }), run({ status: "succeeded", step: "save", version_id: 30, model_calls: 1, input_tokens: 900, output_tokens: 400 })];
    const api = fakeApi({
      ...base,
      "POST /projects/7/analyses": () => ({ status: 202, body: run() }),
      "GET /analyses/11": () => ({ body: statuses.shift() }),
    });
    const { user } = renderApp("/projects/7");

    await user.click(await screen.findByRole("button", { name: "Analyse latest text" }));
    expect(await screen.findByText("Waiting for a worker…")).toBeInTheDocument();

    await poll();
    expect(await screen.findByText("Analysing…")).toBeInTheDocument();
    await poll();

    const link = await screen.findByRole("link", { name: "Review the draft →" });
    expect(link).toHaveAttribute("href", "/versions/30");
    expect(screen.getByText(/1 model calls · 1300 tokens/)).toBeInTheDocument();
    expect(api.find("POST", "/projects/7/analyses")[0].body).toEqual({ answers: [] });

    const pollsSoFar = api.find("GET", "/analyses/11").length;
    await poll();
    expect(api.find("GET", "/analyses/11")).toHaveLength(pollsSoFar);
  });

  it("says when an unchanged input reused an earlier result and can analyse again", async () => {
    const reused = run({ id: 12, status: "succeeded", step: "reuse_check", version_id: 30, reused_from_run_id: 11 });
    const api = fakeApi({
      ...base,
      "POST /projects/7/analyses": (body: { fresh?: boolean }) => ({
        status: 202,
        body: body.fresh ? run({ id: 13, status: "succeeded", step: "save", version_id: 31 }) : reused,
      }),
    });
    const { user } = renderApp("/projects/7");

    await user.click(await screen.findByRole("button", { name: "Analyse latest text" }));
    expect(await screen.findByText(/has not changed since run #11/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Analyse again anyway" }));
    expect(await screen.findByText(/Run #13/)).toBeInTheDocument();
    expect(screen.queryByText(/has not changed since/)).toBeNull();
    expect(api.find("POST", "/projects/7/analyses").map((c) => c.body)).toEqual([
      { answers: [] },
      { answers: [], fresh: true },
    ]);
  });

  it("shows the new draft's questions when the run finishes before start returns", async () => {
    const withQuestion = version({
      content: { ...version().content, clarification_questions: [{ id: "Q1", question: "Which cards?", why_it_matters: "" }] },
    });
    let versions: unknown[] = [];
    fakeApi({
      ...base,
      "GET /projects/7/versions": () => ({ body: versions }),
      "GET /versions/30": withQuestion,
      "POST /projects/7/analyses": () => {
        versions = [{ id: 30 }];
        return { status: 202, body: run({ status: "succeeded", step: "save", version_id: 30 }) };
      },
    });
    const { user } = renderApp("/projects/7");

    await user.click(await screen.findByRole("button", { name: "Analyse latest text" }));

    expect(await screen.findByText("Which cards?", { exact: false })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Review the draft →" })).toHaveAttribute("href", "/versions/30");
  });

  it("cancels a running analysis and resumes it", async () => {
    const api = fakeApi({
      ...base,
      "GET /projects/7/usage": { ...EMPTY_USAGE, runs: [{ id: 11 }] },
      "GET /analyses/11": run({ status: "running", step: "analyze" }),
      "POST /analyses/11/cancel": run({ status: "cancelled" }),
      "POST /analyses/11/resume": () => ({ status: 202, body: run({ status: "pending" }) }),
    });
    const { user } = renderApp("/projects/7");

    await user.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(await screen.findByText("Cancelled.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Resume" }));

    expect(await screen.findByText("Waiting for a worker…")).toBeInTheDocument();
    expect(api.find("POST", "/analyses/11/cancel")).toHaveLength(1);
    expect(api.find("POST", "/analyses/11/resume")).toHaveLength(1);
  });

  it("shows a failed run's readable error", async () => {
    fakeApi({
      ...base,
      "GET /projects/7/usage": { ...EMPTY_USAGE, runs: [{ id: 11 }] },
      "GET /analyses/11": run({ status: "failed", step: "analyze", error: "The model provider is unavailable." }),
    });

    renderApp("/projects/7");

    expect(await screen.findByText("The model provider is unavailable.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Resume" })).toBeInTheDocument();
  });

  it("shows why an analysis cannot start", async () => {
    fakeApi({
      ...base,
      "POST /projects/7/analyses": () => apiError(409, "conflict", "This project already has an analysis in progress."),
    });
    const { user } = renderApp("/projects/7");

    await user.click(await screen.findByRole("button", { name: "Analyse latest text" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("This project already has an analysis in progress.");
  });

  it("sends answers to clarification questions with a new analysis", async () => {
    const withQuestions = version({
      content: {
        ...version().content,
        clarification_questions: [
          { id: "Q1", question: "Which cards?", why_it_matters: "Fees differ." },
          { id: "Q2", question: "Guest checkout?", why_it_matters: "" },
        ],
      },
    });
    const api = fakeApi({
      ...base,
      "GET /projects/7/versions": [{ id: 30 }],
      "GET /versions/30": withQuestions,
      "POST /projects/7/analyses": () => ({ status: 202, body: run() }),
    });
    const { user } = renderApp("/projects/7");

    await user.type(await screen.findByLabelText("Answer to Q1"), "Visa only");
    await user.click(screen.getByRole("button", { name: "Analyse again with answers" }));

    await screen.findByText("Waiting for a worker…");
    expect(api.find("POST", "/projects/7/analyses")[0].body).toEqual({
      answers: [{ question_id: "Q1", answer: "Visa only" }],
    });
  });
});

describe("requirement files (task 16)", () => {
  const uploaded = {
    id: 3, project_id: 7, name: "Shop SRS.docx",
    content_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    size_bytes: 52_000, sha256: "a".repeat(64), characters: 1234, requirement_id: 9,
    uploaded_by: { id: 1, username: "olivia" }, created_at: "2026-12-03T10:00:00Z",
  };

  it("uploads a file as multipart and lists it with a download link", async () => {
    let files: unknown[] = [];
    const api = fakeApi({
      ...base,
      "GET /projects/7/requirement-files": () => ({ body: files }),
      "POST /projects/7/requirement-files": () => {
        files = [uploaded];
        return { status: 201, body: { file: uploaded, requirement: { id: 9, project_id: 7, text: "x", created_by: USER, created_at: "" } } };
      },
    });
    const { user } = renderApp("/projects/7");

    expect(await screen.findByText("No files uploaded yet.")).toBeInTheDocument();
    const file = new File(["made-up"], "Shop SRS.docx", { type: "application/octet-stream" });
    await user.upload(screen.getByLabelText("File"), file);
    await user.click(screen.getByRole("button", { name: "Upload file" }));

    expect(
      await screen.findByText("Extracted 1234 characters from Shop SRS.docx (requirement text #9). You can now run the analysis."),
    ).toBeInTheDocument();
    const call = api.find("POST", "/projects/7/requirement-files")[0];
    expect(call.body).toBeInstanceOf(FormData);
    expect(((call.body as FormData).get("file") as File).name).toBe("Shop SRS.docx");
    expect(call.headers["Content-Type"]).toBeUndefined();
    expect(call.headers["X-CSRFToken"]).toMatch(/^token-/);
    const link = screen.getByRole("link", { name: "Shop SRS.docx" });
    expect(link).toHaveAttribute("href", "/api/requirement-files/3/download");
    expect(screen.getByText("Word")).toBeInTheDocument();
    expect(screen.getByText("51 KB")).toBeInTheDocument();
  });

  it("shows why a file was refused", async () => {
    fakeApi({
      ...base,
      "POST /projects/7/requirement-files": () => apiError(415, "unsupported_type", "Only PDF, Word (DOCX), Markdown and plain text files are accepted."),
    });
    const { user } = renderApp("/projects/7");

    await user.upload(await screen.findByLabelText("File"), new File(["MZ"], "setup.pdf"));
    await user.click(screen.getByRole("button", { name: "Upload file" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Only PDF, Word (DOCX), Markdown and plain text files are accepted.");
  });

  it("lets viewers download but not upload", async () => {
    fakeApi({ ...base, "GET /projects/7": project("viewer"), "GET /projects/7/requirement-files": [uploaded] });
    renderApp("/projects/7");

    expect(await screen.findByRole("link", { name: "Shop SRS.docx" })).toBeInTheDocument();
    expect(screen.queryByLabelText("File")).not.toBeInTheDocument();
  });
});
