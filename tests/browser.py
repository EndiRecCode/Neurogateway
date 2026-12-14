import os
from pathlib import Path

from playwright.sync_api import sync_playwright

admin = Path(".env").read_text().splitlines()[0].split("=")[1]
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = b.new_page(viewport={"width": 1360, "height": 860})
    page.set_default_timeout(4500)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto("http://127.0.0.1:3000")
    page.fill("[name=token]", admin)
    page.get_by_text("Open console").click()
    page.wait_for_selector("table")
    page.get_by_label("Switch theme").click()
    page.set_viewport_size({"width": 390, "height": 844})
    for name in ["Dashboard", "Providers", "Characters", "Playground"]:
        page.locator("nav").get_by_text(name).click()
        assert page.evaluate("document.documentElement.scrollWidth") <= 390, name
        if name == "Providers":
            page.get_by_text("Configure").first.click()
            page.wait_for_selector("input[name=key]")
        if name == "Characters":
            page.get_by_text("New character").click()
            page.fill("[name=name]", "Test Persona")
            page.get_by_text("Save changes").click()
            page.get_by_text("Edit", exact=True).click()
            page.once("dialog", lambda dialog: dialog.accept())
            page.get_by_text("Delete", exact=True).click()
            page.wait_for_selector("text=New character")
    page.get_by_label("Sign out").click()
    page.wait_for_selector("input[name=token]")
    assert not errors, errors
    b.close()
