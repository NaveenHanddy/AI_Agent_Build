import { vi } from "vitest";

import type { Item, Project, Role, Version } from "../api/types";

export interface Call {
  method: string;
  path: string;
  body: unknown;
  headers: Record<string, string>;
}

type Result = { status?: number; body?: unknown };
type Route = unknown | ((body: any, call: Call) => Result | Promise<Result>);

/**
 * Replace fetch with a fake API. `routes` maps "METHOD /path" (without /api, with any query
 * string) to a JSON body, or to a function returning {status, body}. GET /auth/csrf sets a
 * new csrftoken cookie each time (token-1, token-2, ...). Unknown routes return 404.
 */
export function fakeApi(routes: Record<string, Route>) {
  const calls: Call[] = [];
  let tokens = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const path = url.pathname.replace(/^\/api/, "") + url.search;
    const method = init?.method ?? "GET";
    const call: Call = {
      method,
      path,
      body: init?.body instanceof FormData ? init.body : init?.body ? JSON.parse(String(init.body)) : undefined,
      headers: (init?.headers as Record<string, string>) ?? {},
    };
    calls.push(call);
    if (path === "/auth/csrf") {
      document.cookie = `csrftoken=token-${++tokens}; path=/`;
      return new Response(null, { status: 204 });
    }
    const route = routes[`${method} ${path}`];
    if (route === undefined) {
      return json(404, { error: { code: "not_found", message: `No fake for ${method} ${path}` } });
    }
    const result: Result = typeof route === "function" ? await (route as Function)(call.body, call) : { body: route };
    const status = result.status ?? 200;
    return status === 204 ? new Response(null, { status }) : json(status, result.body);
  });
  vi.stubGlobal("fetch", fetchMock);
  return {
    calls,
    writes: () => calls.filter((c) => c.method !== "GET"),
    find: (method: string, path: string) => calls.filter((c) => c.method === method && c.path === path),
  };
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

export const apiError = (status: number, code: string, message: string): Result => ({
  status,
  body: { error: { code, message } },
});

export const USER = { id: 1, username: "olivia", email: "olivia@example.com" };

export function project(role: Role = "owner", overrides: Partial<Project> = {}): Project {
  return {
    id: 7,
    name: "Shop",
    description: "A made-up shop",
    status: "active",
    owner: { id: 1, username: "olivia" },
    role,
    mode: "test_existing",
    major_change_files: 10,
    major_change_lines: 300,
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-02T10:00:00Z",
    ...overrides,
  };
}

export function item(overrides: Partial<Item> = {}): Item {
  return {
    code: "FR-001",
    type: "functional",
    module: "Accounts",
    title: "Log in",
    description: "Customers log in.",
    priority: "must",
    source: "stated",
    status: "active",
    acceptance_criteria: ["Given valid details, when they log in, then they see their account."],
    metric: "",
    target: "",
    unit: "",
    ...overrides,
  };
}

export function version(overrides: Partial<Version> = {}): Version {
  return {
    id: 30,
    project_id: 7,
    number: 1,
    status: "draft",
    source_input_id: 5,
    based_on_id: null,
    approval: null,
    changes: null,
    content: {
      overview: "A made-up shop.",
      modules: [{ name: "Accounts", description: "Sign-in" }],
      dependencies: ["Payment provider"],
      assumptions: ["Cards only"],
      clarification_questions: [],
    },
    items: [item(), item({ code: "FR-002", title: "Pay", source: "inferred" }), item({ code: "NFR-001", type: "non_functional", title: "Fast pages", acceptance_criteria: [], metric: "p95 page load time", target: "2", unit: "seconds" })],
    created_by: { id: 1, username: "olivia" },
    created_at: "2026-12-03T10:00:00Z",
    updated_at: "2026-12-03T10:00:00.123Z",
    ...overrides,
  };
}
