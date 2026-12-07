"""The Stage 2 journey in a real browser (task 24): upload a requirements file, analyse and approve
the requirements, run the design workflow, approve the architecture at its gate, approve the
database design, and download the SRS and the SQL script. The model is the fake provider."""
import re

import pytest
from playwright.sync_api import Page, expect

from ai_models.models import AIModelConfig
from tests.conftest import PASSWORD
from tests.test_architecture_agent import architecture
from tests.test_database_agent import database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def requirement(type, module, title, **extra):
    return {
        "type": type, "module": module, "title": title, "description": f"{title}.", "priority": "must",
        "source": "stated", "acceptance_criteria": [f"{title} works."], **extra,
    }


ANALYSIS = {
    "overview": "A made-up shop where customers buy tea.",
    "modules": [{"name": "Accounts", "description": "Sign-in"}, {"name": "Checkout", "description": "Paying"}],
    "requirements": [
        requirement("functional", "Accounts", "Log in"),
        requirement("functional", "Checkout", "Pay by card"),
        requirement("non_functional", "", "Fast pages", metric="p95 page load time", target="2", unit="seconds",
                    acceptance_criteria=[]),
    ],
    "dependencies": ["Payment provider"],
    "assumptions": [],
    "clarification_questions": [],
}

SRS_FILE = b"""# Tea shop requirements

Customers log in with email and password.
Customers pay by card.
Pages load within 2 seconds.
"""


def test_design_journey(page: Page, fake_provider, tmp_path):
    AIModelConfig.objects.create(provider="fake", model="fake-analyst", purpose="requirement_analysis")
    fake_provider.add_json(ANALYSIS).add_json(architecture()).add_json(database())
    expected_401 = "Failed to load resource: the server responded with a status of 401 (Unauthorized)"
    console_errors, page_errors = [], []
    page.on("console", lambda m: m.type == "error" and m.text != expected_401 and console_errors.append(m.text))
    page.on("pageerror", lambda error: page_errors.append(str(error)))

    # Register and create a project.
    page.goto("/projects")
    page.get_by_role("tab", name="Register").click()
    page.get_by_label("Username").fill("dana")
    page.get_by_label("Email").fill("dana@example.com")
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Create account").click()
    expect(page.get_by_text("Signed in as dana")).to_be_visible()
    page.get_by_label("Name").fill("Tea shop")
    page.get_by_role("button", name="Create project").click()
    expect(page.get_by_role("heading", name="Tea shop")).to_be_visible()

    # Upload a requirements file and analyse it.
    upload = tmp_path / "tea-shop.md"
    upload.write_bytes(SRS_FILE)
    page.get_by_label("File").set_input_files(str(upload))
    page.get_by_role("button", name="Upload file").click()
    expect(page.get_by_text(re.compile(r"Extracted \d+ characters from tea-shop\.md"))).to_be_visible()
    page.get_by_role("button", name="Analyse latest text").click()
    expect(page.get_by_text("Finished.")).to_be_visible(timeout=15_000)
    assert "Customers pay by card." in fake_provider.calls[0].messages[-1].content

    # Approve the requirements.
    page.get_by_role("link", name="Review the draft →").click()
    expect(page.get_by_role("article", name="FR-002 Pay by card")).to_be_visible()
    page.get_by_role("button", name="Approve version 1").click()
    expect(page.get_by_text(re.compile("Approved by dana"))).to_be_visible()
    page.get_by_role("tab", name="SRS document").click()
    with page.expect_download() as srs:
        page.get_by_role("link", name="Download .docx").click()
    assert srs.value.suggested_filename == "Tea_shop-SRS-v1.docx"

    # Run the design workflow; it stops at the architecture gate.
    page.get_by_role("link", name="← Tea shop").click()
    page.get_by_role("tab", name="Design").click()
    page.get_by_role("button", name="Start design").click()
    progress = page.get_by_role("region", name="Workflow progress")
    gate = progress.get_by_role("listitem").filter(has_text="Architecture approval")
    expect(gate.get_by_text("waiting approval")).to_be_visible(timeout=15_000)
    gate.get_by_role("link", name="Review and decide").click()

    # Review the architecture: sections, traceability and both diagrams drawn by Mermaid.
    expect(page.get_by_role("heading", name="Architecture v1")).to_be_visible()
    expect(page.get_by_role("article", name="API")).to_contain_text("CMP-002")
    expect(page.get_by_role("article", name="API")).to_contain_text("FR-001, FR-002")
    for name in ["Components (components)", "Ordering (data flow)"]:
        diagram = page.get_by_role("img", name=name)
        expect(diagram).to_be_visible(timeout=15_000)
        expect(diagram).to_have_attribute("src", re.compile(r"^data:image/svg\+xml"))
    page.get_by_label("Comment (optional)").fill("Good start.")
    page.get_by_role("button", name="Approve version 1").click()
    expect(page.get_by_text(re.compile("Approved by dana"))).to_be_visible()

    # The workflow goes on to the database design.
    page.get_by_role("link", name="← Tea shop").click()
    gate = page.get_by_role("region", name="Workflow progress").get_by_role("listitem").filter(has_text="Database approval")
    expect(gate.get_by_text("waiting approval")).to_be_visible(timeout=15_000)
    gate.get_by_role("link", name="Review and decide").click()
    expect(page.get_by_role("heading", name="Database design v1")).to_be_visible()
    expect(page.get_by_role("article", name="customers")).to_be_visible()
    expect(page.get_by_role("img", name="Entity relationships")).to_be_visible(timeout=15_000)
    with page.expect_download() as sql:
        page.get_by_role("link", name="Download SQL script").click()
    assert sql.value.suggested_filename == "Tea_shop-database-v1-draft.sql"
    script = open(sql.value.path(), encoding="utf-8").read()
    assert script.startswith("-- Database design v1 of project: Tea shop")
    assert "\nBEGIN;\n" in script and "CREATE TABLE customers" in script and script.endswith("COMMIT;\n")
    page.get_by_role("button", name="Approve version 1").click()
    expect(page.get_by_text(re.compile("Approved by dana"))).to_be_visible()

    # The workflow is finished, and the decisions are in the approval history and the activity log.
    page.get_by_role("link", name="← Tea shop").click()
    expect(page.get_by_role("region", name="Workflow progress").get_by_text("succeeded").first).to_be_visible()
    history = page.get_by_role("list", name="Approval history")
    for text in ["requirement v1 by dana", "architecture v1 by dana", "database v1 by dana"]:
        expect(history.get_by_text(re.compile(text))).to_be_visible()
    page.get_by_role("tab", name="Activity").click()
    for text in ["uploaded a requirement file", "exported the SRS", "started a design workflow", "approved a design",
                 "workflow finished"]:
        expect(page.get_by_role("cell", name=text, exact=True).first).to_be_visible()

    assert console_errors == []
    assert page_errors == []
    assert len(fake_provider.calls) == 3
