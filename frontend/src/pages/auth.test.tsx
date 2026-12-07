import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { apiError, fakeApi, project, USER } from "../test/fakeApi";
import { renderApp } from "../test/render";

const loggedOut = { "GET /auth/me": () => apiError(401, "unauthorized", "Authentication required.") };

describe("login and register", () => {
  it("shows the login page without a session and opens projects after login", async () => {
    const api = fakeApi({
      ...loggedOut,
      "POST /auth/login": USER,
      "GET /projects?status=active": [project()],
    });
    const { user } = renderApp("/projects");

    await user.type(await screen.findByLabelText("Username or email"), "olivia");
    await user.type(screen.getByLabelText("Password"), "secret-pass-1");
    await user.click(screen.getByRole("button", { name: "Log in" }));

    expect(await screen.findByRole("link", { name: "Shop" })).toBeInTheDocument();
    expect(screen.getByText("Signed in as olivia")).toBeInTheDocument();
    expect(api.find("POST", "/auth/login")[0].body).toEqual({ login: "olivia", password: "secret-pass-1" });
  });

  it("uses the new CSRF token after login", async () => {
    const api = fakeApi({
      ...loggedOut,
      "POST /auth/login": USER,
      "GET /projects?status=active": [],
      "POST /projects": () => ({ status: 201, body: project() }),
      "GET /projects/7": project(),
      "GET /projects/7/usage": { totals: {}, runs: [] },
      "GET /projects/7/versions": [],
    });
    const { user } = renderApp("/login");
    await user.type(await screen.findByLabelText("Username or email"), "olivia");
    await user.type(screen.getByLabelText("Password"), "secret-pass-1");
    await user.click(screen.getByRole("button", { name: "Log in" }));

    await user.type(await screen.findByLabelText("Name"), "Shop");
    await user.click(screen.getByRole("button", { name: "Create project" }));

    await screen.findByRole("heading", { name: "Shop" });
    const login = api.find("POST", "/auth/login")[0];
    const create = api.find("POST", "/projects")[0];
    expect(login.headers["X-CSRFToken"]).toBe("token-1");
    expect(create.headers["X-CSRFToken"]).toBe("token-2");
  });

  it("shows the server's message for a wrong password", async () => {
    fakeApi({
      ...loggedOut,
      "POST /auth/login": () => apiError(401, "invalid_credentials", "Invalid login or password."),
    });
    const { user } = renderApp("/login");

    await user.type(await screen.findByLabelText("Username or email"), "olivia");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Log in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid login or password.");
  });

  it("registers and shows validation errors from the server", async () => {
    const api = fakeApi({
      ...loggedOut,
      "POST /auth/register": () => apiError(422, "validation_error", "This password is too common."),
    });
    const { user } = renderApp("/login");

    await user.click(await screen.findByRole("tab", { name: "Register" }));
    await user.type(screen.getByLabelText("Username"), "bob");
    await user.type(screen.getByLabelText("Email"), "bob@example.com");
    await user.type(screen.getByLabelText("Password"), "password");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("This password is too common.");
    expect(api.find("POST", "/auth/register")[0].body).toEqual({
      username: "bob",
      email: "bob@example.com",
      password: "password",
    });
  });

  it("clears the error as soon as a field is edited", async () => {
    fakeApi({
      ...loggedOut,
      "POST /auth/login": () => apiError(401, "invalid_credentials", "Invalid login or password."),
    });
    const { user } = renderApp("/login");
    await user.type(await screen.findByLabelText("Username or email"), "olivia");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Log in" }));
    await screen.findByRole("alert");

    await user.type(screen.getByLabelText("Password"), "x");

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("does not carry an error from one tab to the other", async () => {
    fakeApi({
      ...loggedOut,
      "POST /auth/login": () => apiError(401, "invalid_credentials", "Invalid login or password."),
      "POST /auth/register": () => apiError(422, "validation_error", "This password is too common."),
    });
    const { user } = renderApp("/login");
    await user.type(await screen.findByLabelText("Username or email"), "olivia");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Log in" }));
    await screen.findByRole("alert");

    await user.click(screen.getByRole("tab", { name: "Register" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    await user.type(screen.getByLabelText("Username"), "bob");
    await user.type(screen.getByLabelText("Email"), "bob@example.com");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    await screen.findByRole("alert");

    await user.click(screen.getByRole("tab", { name: "Log in" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("keeps the error's space whether or not there is an error, so the form doesn't move", async () => {
    fakeApi({
      ...loggedOut,
      "POST /auth/login": () => apiError(401, "invalid_credentials", "Invalid login or password."),
    });
    const { user } = renderApp("/login");
    const button = await screen.findByRole("button", { name: "Log in" });
    const slot = button.previousElementSibling!;
    expect(slot).toHaveClass("form-error");
    expect(slot).toBeEmptyDOMElement();

    await user.type(screen.getByLabelText("Username or email"), "olivia");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(button);

    expect(await screen.findByRole("alert")).toBe(slot.firstElementChild);
    expect(button.previousElementSibling).toBe(slot);
  });

  it("says the API server isn't answering when another program replies", async () => {
    // What a different app on the API's port gives back: a 404 that isn't the API's JSON.
    fakeApi({ ...loggedOut, "POST /auth/register": () => ({ status: 404 }) });
    const { user } = renderApp("/login");

    await user.click(await screen.findByRole("tab", { name: "Register" }));
    await user.type(screen.getByLabelText("Username"), "bob");
    await user.type(screen.getByLabelText("Email"), "bob@example.com");
    await user.type(screen.getByLabelText("Password"), "a-long-pass-1");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The API server didn't answer as expected (HTTP 404).");
    expect(alert).toHaveTextContent("docs/SETUP.md");
  });

  it("keeps an existing session after a reload", async () => {
    fakeApi({ "GET /auth/me": USER, "GET /projects?status=active": [project()] });

    renderApp("/projects");

    expect(await screen.findByRole("link", { name: "Shop" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
  });

  it("logs out and returns to the login page", async () => {
    const api = fakeApi({ "GET /auth/me": USER, "GET /projects?status=active": [], "POST /auth/logout": () => ({ status: 204 }) });
    const { user } = renderApp("/projects");

    await user.click(await screen.findByRole("button", { name: "Log out" }));

    expect(await screen.findByLabelText("Username or email")).toBeInTheDocument();
    expect(api.find("POST", "/auth/logout")).toHaveLength(1);
  });

  it("returns to the login page when the session ends", async () => {
    fakeApi({ "GET /auth/me": USER, "GET /projects?status=active": () => apiError(401, "unauthorized", "Authentication required.") });

    renderApp("/projects");

    expect(await screen.findByLabelText("Username or email")).toBeInTheDocument();
  });
});
