import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { fakeApi, project, USER, version } from "../test/fakeApi";
import { renderApp } from "../test/render";

function showSrs(markdown: string) {
  fakeApi({
    "GET /auth/me": USER,
    "GET /projects/7": project("viewer"),
    "GET /versions/30": version(),
    "GET /versions/30/srs": { version_id: 30, number: 1, status: "draft", markdown },
  });
  const view = renderApp("/versions/30");
  return view;
}

describe("SRS document", () => {
  it("renders the markdown", async () => {
    const { user } = showSrs("# Software Requirements Specification: Shop\n\n## 1. Overview\n\nA made-up shop.\n\n- **Status:** Draft (not approved)\n");

    await user.click(await screen.findByRole("tab", { name: "SRS document" }));

    expect(await screen.findByRole("heading", { level: 1, name: /Software Requirements Specification: Shop/ })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "1. Overview" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download .md" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download .docx" })).toHaveAttribute("href", "/api/versions/30/export?format=docx");
    expect(screen.getByRole("link", { name: "Download .pdf" })).toHaveAttribute("href", "/api/versions/30/export?format=pdf");
    expect(screen.getByText("This version is a draft: Word and PDF exports are marked DRAFT.")).toBeInTheDocument();
  });

  it("does not show the draft note for an approved version", async () => {
    fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("viewer"),
      "GET /versions/30": version(),
      "GET /versions/30/srs": { version_id: 30, number: 1, status: "approved", markdown: "# SRS\n" },
    });
    const { user } = renderApp("/versions/30");

    await user.click(await screen.findByRole("tab", { name: "SRS document" }));

    expect(await screen.findByRole("link", { name: "Download .pdf" })).toBeInTheDocument();
    expect(screen.queryByText(/exports are marked DRAFT/)).toBeNull();
  });

  it("never renders raw HTML or script URLs from the document", async () => {
    const hostile = [
      "# Title",
      "",
      "<script>window.hacked = true</script>",
      "",
      '<img src="x" onerror="window.hacked = true">',
      "",
      "<b>bold html</b>",
      "",
      "[click me](javascript:alert(1))",
      "",
      "![tracker](javascript:alert(2))",
    ].join("\n");
    const { user } = showSrs(hostile);

    await user.click(await screen.findByRole("tab", { name: "SRS document" }));
    const srs = await screen.findByTestId("srs");

    expect(srs.querySelector("script")).toBeNull();
    expect(srs.querySelector("img[onerror]")).toBeNull();
    expect(srs.querySelector("b")).toBeNull();
    for (const element of srs.querySelectorAll("[href], [src]")) {
      expect(element.getAttribute("href") ?? element.getAttribute("src")).not.toMatch(/^javascript:/i);
    }
    expect((window as unknown as { hacked?: boolean }).hacked).toBeUndefined();
  });

  it("shows model text as plain text in the requirement list", async () => {
    fakeApi({
      "GET /auth/me": USER,
      "GET /projects/7": project("viewer"),
      "GET /versions/30": version({
        items: [{ ...version().items[0], title: "<img src=x onerror=alert(1)>", description: "<script>alert(1)</script>" }],
      }),
    });
    renderApp("/versions/30");

    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(screen.getByText("<script>alert(1)</script>")).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
  });
});
