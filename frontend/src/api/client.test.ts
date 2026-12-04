import { describe, expect, it, vi } from "vitest";

import { fakeApi, apiError } from "../test/fakeApi";
import { ApiError, request, setUnauthorizedHandler } from "./client";

describe("API client", () => {
  it("fetches a CSRF token before the first write and sends it as X-CSRFToken", async () => {
    const api = fakeApi({ "POST /projects": () => ({ status: 201, body: { id: 1 } }) });

    await request("POST", "/projects", { name: "Shop" });

    expect(api.calls.map((c) => `${c.method} ${c.path}`)).toEqual(["GET /auth/csrf", "POST /projects"]);
    expect(api.calls[1].headers["X-CSRFToken"]).toBe("token-1");
    expect(api.calls[1].body).toEqual({ name: "Shop" });
  });

  it("does not send the CSRF header on reads", async () => {
    const api = fakeApi({ "GET /projects": [] });

    await request("GET", "/projects");

    expect(api.calls).toHaveLength(1);
    expect(api.calls[0].headers["X-CSRFToken"]).toBeUndefined();
  });

  it("turns the error shape into an ApiError with the server's message", async () => {
    fakeApi({ "POST /projects": () => apiError(422, "validation_error", "Name must not be blank.") });

    const error = await request("POST", "/projects", {}).catch((e) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, code: "validation_error", message: "Name must not be blank." });
  });

  it("reports a 401 outside the auth endpoints as an ended session", async () => {
    fakeApi({
      "GET /projects": () => apiError(401, "unauthorized", "Authentication required."),
      "GET /auth/me": () => apiError(401, "unauthorized", "Authentication required."),
    });
    const ended = vi.fn();
    setUnauthorizedHandler(ended);

    await request("GET", "/auth/me").catch(() => undefined);
    expect(ended).not.toHaveBeenCalled();
    await request("GET", "/projects").catch(() => undefined);
    expect(ended).toHaveBeenCalledTimes(1);
    setUnauthorizedHandler(null);
  });

  it("gives a readable message when the server cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    const error = (await request("GET", "/projects").catch((e: unknown) => e)) as Error;

    expect(error.message).toMatch(/Could not reach the server/);
  });
});
