"""Browser crawl for Filo.

Drives the real UI in Chromium, exercising every screen and interaction, and
reports console errors, failed network requests, broken links and navigation
dead ends.

Run with the server already listening:  python3.11 tests/crawl_ui.py
"""

from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get("FILO_TEST_BASE", "http://127.0.0.1:5000")
SHOTS = os.environ.get("FILO_SHOT_DIR", "/tmp/filo-shots")

PASS, FAIL, WARN = [], [], []


def check(name, ok, detail=""):
    if ok:
        PASS.append(name)
        print(f"  PASS  {name}")
    else:
        FAIL.append(name)
        print(f"  FAIL  {name} {detail}")


def warn(name, detail=""):
    WARN.append(name)
    print(f"  WARN  {name} {detail}")


def reset_workspaces():
    """Start from an empty library so the crawl does not depend on what other
    suites happened to leave behind."""
    try:
        import requests

        data = requests.get(f"{BASE}/api/workspaces", timeout=10).json()
        for workspace in data.get("workspaces", []):
            requests.delete(f"{BASE}/api/workspaces/{workspace['slug']}", timeout=10)
    except Exception:
        pass


def run():
    os.makedirs(SHOTS, exist_ok=True)
    reset_workspaces()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})

        console_errors: list = []
        page_errors: list = []
        failed_requests: list = []
        requested_urls: list = []

        page.on("console", lambda m: console_errors.append(f"{m.type}: {m.text}")
                if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        page.on("request", lambda r: requested_urls.append(r.url))
        page.on("requestfailed",
                lambda r: failed_requests.append(f"{r.method} {r.url} :: {r.failure}"))
        page.on("response", lambda r: failed_requests.append(
            f"{r.request.method} {r.url} :: HTTP {r.status}")
            if r.status >= 400 else None)

        print("\n=== 1. Landing screen ===")
        page.goto(BASE, wait_until="networkidle")
        page.wait_for_timeout(600)
        check("landing renders", page.is_visible("#screen-landing"))
        check("landing title present", page.is_visible(".landing-card .title"))
        check("START button present", page.is_visible("#btn-landing-start"))
        check("theme toggle present", page.is_visible("#theme-toggle"))
        page.screenshot(path=f"{SHOTS}/01-landing.png", full_page=True)

        # With no workspaces yet the "your subjects" section must be hidden.
        check("existing-workspaces section hidden when empty",
              page.eval_on_selector("#landing-existing", "e => e.hidden") is True)

        print("\n=== 2. Theme toggle ===")
        before = page.get_attribute("html", "data-theme")
        page.click("#theme-toggle")
        page.wait_for_timeout(400)
        after = page.get_attribute("html", "data-theme")
        check("theme toggles", before != after, f"{before} -> {after}")
        check("theme persists to localStorage",
              page.evaluate("localStorage.getItem('filo-theme')") == after)
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(400)
        check("theme survives reload",
              page.get_attribute("html", "data-theme") == after)
        page.click("#theme-toggle")
        page.wait_for_timeout(300)

        print("\n=== 3. Create workspace ===")
        page.click("#btn-landing-start")
        page.wait_for_timeout(700)
        check("START reaches create screen", page.is_visible("#screen-create"),
              f"url={page.url}")
        check("create URL is /create", "/create" in page.url, f"url={page.url}")
        check("name field present", page.is_visible("#input-workspace-name"))
        check("drop zone present", page.is_visible("#drop-zone"))
        check("NEXT disabled before input", page.is_disabled("#btn-create-next"))
        page.screenshot(path=f"{SHOTS}/03-create.png", full_page=True)

        page.fill("#input-workspace-name", "Crawler Subject")
        page.set_input_files("#file-input", {
            "name": "crawl.md",
            "mimeType": "text/markdown",
            "buffer": b"# Crawler\n\nGraph traversal uses BFS and DFS.\n",
        })
        page.wait_for_timeout(400)
        check("NEXT enabled after file chosen", not page.is_disabled("#btn-create-next"))
        check("file feedback shown", "crawl.md" in page.inner_text("#dz-feedback"))

        page.click("#btn-create-next")
        page.wait_for_timeout(2500)
        check("upload reaches processing", page.is_visible("#screen-processing"),
              f"url={page.url}")
        page.screenshot(path=f"{SHOTS}/04-processing.png", full_page=True)

        # wait for indexing to finish
        for _ in range(40):
            if not page.is_disabled("#btn-processing-start"):
                break
            page.wait_for_timeout(500)
        check("indexing completes and enables START",
              not page.is_disabled("#btn-processing-start"))
        page.screenshot(path=f"{SHOTS}/05-processing-done.png", full_page=True)

        print("\n=== 4. Chat ===")
        page.click("#btn-processing-start")
        page.wait_for_timeout(1400)
        check("START reaches chat", page.is_visible("#screen-chat"), f"url={page.url}")
        check("chat URL carries slug", "slug=" in page.url, f"url={page.url}")
        check("subject badge shows workspace name",
              page.inner_text("#chat-subject-badge").strip() == "Crawler Subject",
              f"got {page.inner_text('#chat-subject-badge')!r}")
        check("model selector populated",
              page.eval_on_selector_all("#select-model option", "els => els.length") > 0)
        model_values = page.eval_on_selector_all(
            "#select-model option", "els => els.map(e => e.value)")
        check("model selector excludes embedding models",
              not any("embed" in m.lower() for m in model_values), str(model_values))
        check("selected model is a chat model",
              page.eval_on_selector("#select-model", "e => e.value") not in
              ("", None) and "embed" not in
              page.eval_on_selector("#select-model", "e => e.value").lower(),
              page.eval_on_selector("#select-model", "e => e.value"))
        page.screenshot(path=f"{SHOTS}/06-chat.png", full_page=True)

        # Send a message and wait for the stream
        page.fill("#input-chat", "What is graph traversal?")
        page.click("#btn-chat-send")
        page.wait_for_timeout(1000)
        check("user message appears",
              "What is graph traversal?" in page.inner_text("#chat-messages"))
        for _ in range(60):
            if page.query_selector(".msg-sources"):
                break
            page.wait_for_timeout(500)
        check("citations panel rendered", bool(page.query_selector(".msg-sources")))
        src_text = page.inner_text(".msg-sources") if page.query_selector(".msg-sources") else ""
        check("citations are expanded by default",
              page.eval_on_selector(".msg-sources", "e => e.open") is True)
        check("citation names the file", "crawl.md" in src_text, f"got {src_text[:120]!r}")
        check("citation shows a page", "p. " in src_text, f"got {src_text[:120]!r}")
        check("citation shows an excerpt", "Graph traversal" in src_text,
              f"got {src_text[:160]!r}")
        page.screenshot(path=f"{SHOTS}/07-chat-answer.png", full_page=True)

        print("\n=== 5. Chat -> documents drawer -> documents -> hub -> landing ===")
        page.click("#btn-chat-docs")
        page.wait_for_timeout(1200)
        check("documents drawer opens from chat",
              page.is_visible("#chat-docs-drawer"), f"url={page.url}")
        check("documents drawer lists the file",
              "crawl.md" in page.inner_text("#chat-docs-list"),
              page.inner_text("#chat-docs-list")[:120])
        page.screenshot(path=f"{SHOTS}/08a-chat-drawer.png", full_page=True)

        page.click("#btn-chat-docs-manage")
        page.wait_for_timeout(1200)
        check("documents screen reachable from chat",
              page.is_visible("#screen-documents"), f"url={page.url}")
        check("documents URL has slug", "/documents/" in page.url, f"url={page.url}")
        check("documents lists the file", "crawl.md" in page.inner_text("#docs-list"))
        page.screenshot(path=f"{SHOTS}/08-documents.png", full_page=True)

        page.click("#btn-docs-back")
        page.wait_for_timeout(900)
        check("documents -> hub", page.is_visible("#screen-hub"), f"url={page.url}")

        page.click("#btn-hub-new")
        page.wait_for_timeout(700)
        check("hub -> create", page.is_visible("#screen-create"), f"url={page.url}")

        page.click("#btn-create-back")
        page.wait_for_timeout(700)
        check("create -> landing", page.is_visible("#screen-landing"), f"url={page.url}")

        print("\n=== 6. Existing workspace reachable from landing ===")
        count = page.inner_text("#landing-workspace-count")
        check("landing counts existing workspaces", "1" in count, f"got {count!r}")
        check("existing-workspaces section now visible",
              page.eval_on_selector("#landing-existing", "e => e.hidden") is False)
        check("landing lists the subject link",
              page.is_visible(".landing-subject"))
        check("landing subject link names the workspace",
              "Crawler Subject" in page.inner_text("#landing-subject-list"))
        page.screenshot(path=f"{SHOTS}/02-landing-with-workspaces.png", full_page=True)

        # THE KEY QUESTION: with workspaces present, can the user reach them?
        page.click("#btn-landing-workspaces")
        page.wait_for_timeout(1100)
        check("landing link reaches the hub", page.is_visible("#screen-hub"),
              f"url={page.url}")
        check("hub URL is correct", "/hub" in page.url, f"url={page.url}")
        check("hub shows the workspace card",
              "Crawler Subject" in page.inner_text("#workspace-grid"),
              page.inner_text("#workspace-grid")[:120])
        page.screenshot(path=f"{SHOTS}/02b-hub-from-landing.png", full_page=True)
        page.go_back(wait_until="networkidle")
        page.wait_for_timeout(900)
        check("back returns to landing", page.is_visible("#screen-landing"),
              f"url={page.url}")

        # Clicking a subject on the landing page opens its chat.
        page.click(".landing-subject")
        page.wait_for_timeout(1300)
        check("landing subject opens its chat", page.is_visible("#screen-chat"),
              f"url={page.url}")
        check("chat opened for the right subject",
              page.inner_text("#chat-subject-badge").strip() == "Crawler Subject",
              f"got {page.inner_text('#chat-subject-badge')!r}")
        page.goto(BASE, wait_until="networkidle")
        page.wait_for_timeout(700)

        print("\n=== 7. Deep links ===")
        page.goto(f"{BASE}/hub", wait_until="networkidle")
        page.wait_for_timeout(900)
        check("direct /hub works", page.is_visible("#screen-hub"), f"url={page.url}")
        check("hub shows the card", "Crawler Subject" in page.inner_text("#workspace-grid"))
        page.screenshot(path=f"{SHOTS}/09-hub.png", full_page=True)

        page.goto(f"{BASE}/workspace/crawler-subject", wait_until="networkidle")
        page.wait_for_timeout(1400)
        check("direct /workspace/<slug> works", page.is_visible("#screen-chat"),
              f"url={page.url}")
        page.screenshot(path=f"{SHOTS}/10-deeplink-chat.png", full_page=True)

        page.goto(f"{BASE}/documents/crawler-subject", wait_until="networkidle")
        page.wait_for_timeout(1200)
        check("direct /documents/<slug> works", page.is_visible("#screen-documents"),
              f"url={page.url}")
        check("documents deep link shows the subject name",
              "Crawler Subject" in page.inner_text("#docs-title"),
              f"got {page.inner_text('#docs-title')!r}")

        print("\n=== 8. Browser back/forward ===")
        page.goto(BASE, wait_until="networkidle")
        page.wait_for_timeout(500)
        page.click("#btn-landing-start")
        page.wait_for_timeout(700)
        page.go_back(wait_until="networkidle")
        page.wait_for_timeout(700)
        check("back from create returns to landing",
              page.is_visible("#screen-landing"), f"url={page.url}")
        page.go_forward(wait_until="networkidle")
        page.wait_for_timeout(700)
        check("forward returns to create", page.is_visible("#screen-create"),
              f"url={page.url}")

        print("\n=== 9. Add a second document to an existing workspace ===")
        page.goto(f"{BASE}/documents/crawler-subject", wait_until="networkidle")
        page.wait_for_timeout(1100)
        page.click("#btn-docs-add")
        page.wait_for_timeout(800)
        check("add-document opens create in add mode",
              page.is_visible("#screen-create"), f"url={page.url}")
        check("name field is locked to the workspace",
              page.eval_on_selector("#input-workspace-name", "e => e.readOnly") is True)
        page.set_input_files("#file-input", {
            "name": "second.md",
            "mimeType": "text/markdown",
            "buffer": b"# Second\n\nBinary search splits an array in half.\n",
        })
        page.wait_for_timeout(400)
        page.click("#btn-create-next")
        page.wait_for_timeout(2500)
        for _ in range(40):
            if not page.is_disabled("#btn-processing-start"):
                break
            page.wait_for_timeout(500)
        page.click("#btn-processing-start")
        page.wait_for_timeout(1400)
        page.goto(f"{BASE}/documents/crawler-subject", wait_until="networkidle")
        page.wait_for_timeout(1200)
        docs_text = page.inner_text("#docs-list")
        check("second document added to the SAME workspace",
              "crawl.md" in docs_text and "second.md" in docs_text, docs_text[:150])
        workspaces = page.request.get(f"{BASE}/api/workspaces").json()["workspaces"]
        check("no duplicate workspace created", len(workspaces) == 1,
              f"{[w['slug'] for w in workspaces]}")
        page.screenshot(path=f"{SHOTS}/11-two-docs.png", full_page=True)

        print("\n=== 10. Delete a workspace ===")
        page.goto(f"{BASE}/hub", wait_until="networkidle")
        page.wait_for_timeout(900)
        page.hover(".workspace-card")
        page.wait_for_timeout(300)
        check("delete button appears on hover", page.is_visible(".card-delete"))
        page.on("dialog", lambda d: d.accept())
        page.click(".card-delete")
        page.wait_for_timeout(1500)
        check("workspace deleted", "Crawler Subject" not in page.inner_text("#workspace-grid"))
        check("empty state shown after delete",
              page.is_visible("#hub-empty"))

        print("\n=== 11. Mobile viewport ===")
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(BASE, wait_until="networkidle")
        page.wait_for_timeout(700)
        page.screenshot(path=f"{SHOTS}/12-mobile-landing.png", full_page=True)
        overlap = page.evaluate("""() => {
            const t = document.querySelector('.theme-toggle').getBoundingClientRect();
            const c = document.querySelector('.landing-card').getBoundingClientRect();
            return !(t.right < c.left || t.left > c.right || t.bottom < c.top || t.top > c.bottom);
        }""")
        check("theme toggle does not overlap the landing card", not overlap)
        page.goto(f"{BASE}/hub", wait_until="networkidle")
        page.wait_for_timeout(800)
        page.screenshot(path=f"{SHOTS}/13-mobile-hub.png", full_page=True)

        print("\n=== 12. Console / network health ===")
        real_console = [e for e in console_errors
                        if "favicon" not in e.lower()
                        and "404" not in e
                        and "Failed to load resource" not in e]
        check("no JS console errors", not real_console, str(real_console[:3]))
        check("no uncaught page exceptions", not page_errors, str(page_errors[:3]))
        real_failed = [f for f in failed_requests if "favicon" not in f]
        check("no failed network requests", not real_failed, str(real_failed[:3]))

        # The offline promise: nothing may be fetched from a remote origin.
        external = [u for u in requested_urls if not u.startswith(BASE)]
        check("no external network requests", not external, str(external[:3]))

        browser.close()

    print("\n" + "=" * 60)
    print(f"  {len(PASS)} passed, {len(FAIL)} failed, {len(WARN)} warnings")
    if FAIL:
        print("  FAILED:")
        for f in FAIL:
            print(f"    - {f}")
    print("=" * 60)
    print(f"  screenshots in {SHOTS}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(run())
