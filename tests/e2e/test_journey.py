"""The main journey in a real browser: register, create a project, submit text, analyse,
review, edit, approve, read the SRS and the activity log. The model is the fake provider."""
import re

import pytest
from playwright.sync_api import Page, expect

from ai_models.models import AIModelConfig
from tests.conftest import PASSWORD

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

ANALYSIS = {
    "overview": "A made-up shop where customers buy tea.",
    "modules": [{"name": "Accounts", "description": "Sign-in"}, {"name": "Checkout", "description": ""}],
    "requirements": [
        {
            "type": "functional",
            "module": "Accounts",
            "title": "Log in",
            "description": "Customers log in with email and password.",
            "priority": "must",
            "source": "stated",
            "acceptance_criteria": ["Given valid details, when they log in, then they see their account."],
        },
        {
            "type": "functional",
            "module": "Checkout",
            "title": "Gift wrapping",
            "description": "Customers can ask for gift wrapping.",
            "priority": "could",
            "source": "inferred",
            "acceptance_criteria": ["Given an order, when gift wrap is chosen, then the order shows it."],
        },
        {
            "type": "non_functional",
            "module": "",
            "title": "Fast pages",
            "description": "Pages load within 2 seconds.",
            "priority": "should",
            "source": "stated",
            "acceptance_criteria": [],
            "metric": "page load time",
            "target": "2",
            "unit": "seconds",
        },
    ],
    "dependencies": ["Payment provider"],
    "assumptions": ["Card payments only"],
    "clarification_questions": [{"id": "Q1", "question": "Which cards are accepted?", "why_it_matters": "Fees differ."}],
}


def test_requirement_journey(page: Page, fake_provider):
    AIModelConfig.objects.create(provider="fake", model="fake-analyst", purpose="requirement_analysis")
    fake_provider.add_json(ANALYSIS, input_tokens=900, output_tokens=400)
    # Chrome logs every 4xx response as a console error; the only expected one is the 401 from
    # GET /api/auth/me while logged out. Anything else, or any uncaught exception, fails the test.
    expected_401 = "Failed to load resource: the server responded with a status of 401 (Unauthorized)"
    console_errors, page_errors = [], []
    page.on("console", lambda m: m.type == "error" and m.text != expected_401 and console_errors.append(m.text))
    page.on("pageerror", lambda error: page_errors.append(str(error)))

    # Register.
    page.goto("/projects")
    page.get_by_role("tab", name="Register").click()
    page.get_by_label("Username").fill("nina")
    page.get_by_label("Email").fill("nina@example.com")
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Create account").click()
    expect(page.get_by_text("Signed in as nina")).to_be_visible()

    # Create a project.
    page.get_by_label("Name").fill("Tea shop")
    page.get_by_label("Description").fill("Made-up project for the e2e test")
    page.get_by_role("button", name="Create project").click()
    expect(page.get_by_role("heading", name="Tea shop")).to_be_visible()

    # Submit text and analyse it.
    page.get_by_label("Requirements").fill("Made-up tea shop: customers log in and pay by card. Pages are fast.")
    page.get_by_role("button", name="Save text").click()
    expect(page.get_by_text(re.compile("Saved requirement text"))).to_be_visible()
    page.get_by_role("button", name="Analyse latest text").click()
    expect(page.get_by_text("Finished.")).to_be_visible(timeout=15_000)
    expect(page.get_by_text("Which cards are accepted?")).to_be_visible()
    page.get_by_role("link", name="Review the draft →").click()

    # Review the draft.
    expect(page.get_by_role("heading", name="Version 1")).to_be_visible()
    expect(page.get_by_role("article", name="FR-001 Log in")).to_be_visible()
    expect(page.get_by_role("article", name="FR-002 Gift wrapping").get_by_text("inferred (not stated)")).to_be_visible()
    expect(page.get_by_role("article", name="NFR-001 Fast pages")).to_be_visible()

    # Edit: rename one, remove the inferred one, add a new one.
    page.get_by_role("button", name="Edit", exact=True).click()
    first = page.get_by_role("group", name="FR-001", exact=True)
    first.get_by_label("Title").fill("Log in securely")
    page.get_by_role("button", name="Remove FR-002").click()
    page.get_by_role("button", name="Add functional requirement").click()
    added = page.get_by_role("group", name="New requirement")
    added.get_by_label("Title").fill("Search teas")
    added.get_by_label("Description").fill("Customers search teas by name.")
    added.get_by_label("Acceptance criteria (one per line)").fill("Matching teas are listed")
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text("Changes saved.")).to_be_visible()
    expect(page.get_by_role("article", name="FR-001 Log in securely")).to_be_visible()
    expect(page.get_by_role("article", name="FR-003 Search teas")).to_be_visible()
    removed = page.get_by_role("heading", name="Removed in this version").locator("xpath=..")
    expect(removed.get_by_role("article", name="FR-002 Gift wrapping")).to_be_visible()

    # Approve.
    page.get_by_label("Comment (optional)").fill("Ready for design.")
    page.get_by_role("button", name="Approve version 1").click()
    expect(page.get_by_text(re.compile("Approved by nina"))).to_be_visible()
    expect(page.get_by_role("button", name="Edit as new draft")).to_be_visible()

    # Read the SRS.
    page.get_by_role("tab", name="SRS document").click()
    srs = page.get_by_test_id("srs")
    expect(srs.get_by_role("heading", level=1)).to_contain_text("Tea shop")
    expect(srs).to_contain_text("FR-001")
    expect(srs).to_contain_text("Log in securely")
    expect(srs).to_contain_text("FR-003")
    # The removed item is not a requirement any more: it is only listed in the appendix.
    expect(srs.get_by_role("heading", name=re.compile("^FR-001"))).to_have_count(1)
    expect(srs.get_by_role("heading", name=re.compile("^FR-002"))).to_have_count(0)
    expect(srs.get_by_role("heading", name="Appendix: Removed in this version")).to_be_visible()
    expect(srs.get_by_role("listitem").filter(has_text="FR-002: Gift wrapping")).to_have_count(1)
    expect(srs).to_contain_text("Ready for design.")

    # The owner's activity log has the journey.
    page.get_by_role("link", name="← Tea shop").click()
    page.get_by_role("tab", name="Activity").click()
    for text in [
        "created the project",
        "submitted requirement text",
        "started an analysis",
        "analysis finished",
        "edited a version",
        "approved a version",
    ]:
        expect(page.get_by_role("cell", name=text, exact=True)).to_be_visible()

    # Log out.
    page.get_by_role("button", name="Log out").click()
    expect(page.get_by_label("Username or email")).to_be_visible()

    assert console_errors == []
    assert page_errors == []
    assert len(fake_provider.calls) == 1
