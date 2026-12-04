import { act, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Analysis } from "../api/types";
import { apiError, fakeApi, project, USER, version } from "../test/fakeApi";
import { renderApp } from "../test/render";

const EMPTY_USAGE = { totals: { runs: 0, model_calls: 0, input_tokens: 0, output_tokens: 0, duration_ms: 0 }, runs: [] };

function run(overrides: Partial<Analysis> = {}): Analysis {
  return {
    id: 11, project_id: 7, status: "pending", step: "", error: "", source_input_id: 5, version_id: null,
    model: "", prompt_version: "", created_by: { id: 1, username: "olivia" }, created_at: "2026-12-03T10:00:00Z",
    started_at: null, finished_at: null, model_calls: 0, input_tokens: 0, output_tokens: 0, ...overrides,
  };
}

const base = {
  "GET /auth/me": USER,
  "GET /projects/7": project("editor"),
  "GET /projects/7/usage": EMPTY_USAGE,
  "GET /projects/7/versions": [],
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
