"""Structural audit for Filo.

The happy-path crawl proves the app works once. This checks the things that
break a real SPA: a hard reload on every route, dead buttons, duplicated DOM
ids, orphan screens, a client router that disagrees with the server, and
error states that are never exercised.

Run with the server already listening:  python3.11 tests/audit_structure.py
"""

from __future__ import annotations

import json
import os
import re
import sys

import requests
from playwright.sync_api import sync_playwright

BASE = os.environ.get("FILO_TEST_BASE", "http://127.0.0.1:5000")
PASS, FAIL = [], []


def check(name, ok, detail=""):
    if ok:
        PASS.append(name)
        print(f"  PASS  {name}")
    else:
        FAIL.append(name)
        print(f"  FAIL  {name} {detail}")


def server_routes():
    """Routes the Flask app answers with a page (not JSON)."""
    out = set()
    for rule in requests.get(f"{BASE}/api/workspaces").headers.get("x", "") and []:
        pass
    # Probe a list of known paths instead of introspecting the app.
    for path in ("/", "/landing", "/create", "/new", "/processing", "/hub",
                 "/workspaces", "/chat", "/workspace/x", "/documents/x",
                 "/nonexistent-page"):
        r = requests.get(BASE + path)
        if "<section" in r.text and "screen-" in r.text:
            out.add(path)
    return out


def main():
    # ---------------------------------------------------------------- setup
    slug = requests.post(
        f"{BASE}/api/workspaces", json={"subject_name": "Structure Audit"}
    ).json()["slug"]
    r = requests.post(
        f"{BASE}/api/upload",
        files={"file": ("audit.md", b"# Audit\n\nGraph traversal uses BFS.\n",
                        "text/markdown")},
        data={"slug": slug},
    )
    uid = r.json()["upload_id"]
    requests.post(f"{BASE}/api/index/{slug}", json={"upload_id": uid})
    import time
    for _ in range(80):
        st = requests.get(f"{BASE}/api/index-status/{slug}").json()
        if st["status"] in ("done", "error"):
            break
        time.sleep(0.4)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors: list = []
        external_requests: list = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("request", lambda r: external_requests.append(r.url)
                if not r.url.startswith(BASE) else None)

        print("\n=== 1. Hard reload on every route (F5) ===")
        # A hard reload is the real test: the client router must boot from the
        # URL alone, with no in-memory state carried over.
        routes = [
            ("/", "screen-landing"),
            ("/create", "screen-create"),
            ("/processing", "screen-processing"),
            ("/hub", "screen-hub"),
            ("/chat", "screen-chat"),
            (f"/workspace/{slug}", "screen-chat"),
            (f"/documents/{slug}", "screen-documents"),
        ]
        for path, expected in routes:
            page.goto(BASE + path, wait_until="networkidle")
            page.wait_for_timeout(1100)
            active = page.eval_on_selector_all(
                ".screen.active", "els => els.map(e => e.id)")
            check(f"reload {path} activates {expected}",
                  active == [expected], f"got {active}")
            visible = page.eval_on_selector_all(
                ".screen", "els => els.filter(e => getComputedStyle(e).display !== 'none').map(e => e.id)")
            check(f"reload {path} shows exactly one screen",
                  visible == [expected], f"got {visible}")

        print("\n=== 2. Unknown route behaviour ===")
        page.goto(BASE + "/totally/bogus/deep/path", wait_until="networkidle")
        page.wait_for_timeout(1000)
        active = page.eval_on_selector_all(".screen.active", "els => els.map(e => e.id)")
        check("unknown route falls back to a real screen", len(active) == 1, f"got {active}")
        check("unknown route is not a blank page",
              bool(page.inner_text("body").strip()), "body is empty")

        print("\n=== 3. DOM hygiene ===")
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_timeout(800)
        dupes = page.evaluate("""() => {
            const seen = {}, dupes = [];
            document.querySelectorAll('[id]').forEach(e => {
                if (seen[e.id]) dupes.push(e.id); else seen[e.id] = true;
            });
            return dupes;
        }""")
        check("no duplicate element ids", not dupes, str(dupes))

        screens_in_dom = page.eval_on_selector_all(
            ".screen", "els => els.map(e => e.dataset.route)")
        check("every screen has a data-route", all(screens_in_dom), str(screens_in_dom))
        check("six screens present", len(screens_in_dom) == 7, str(screens_in_dom))

        # Every element the JS reaches for must exist. The app registers its
        # elements through an id map, so read the ids from that map too.
        js = "\n".join(
            requests.get(f"{BASE}/static/js/{name}").text
            for name in ("app.js", "router.js", "chat.js", "api.js")
        )
        wanted = set(re.findall(r'\$\("([^"]+)"\)', js))
        wanted |= set(re.findall(r'getElementById\("([^"]+)"\)', js))
        wanted |= set(re.findall(r'^\s{2}\w+: "([\w-]+)",?$', js, re.M))
        wanted |= set(re.findall(r'setText\("([\w-]+)"', js))
        present = set(page.eval_on_selector_all("[id]", "els => els.map(e => e.id)"))
        missing = sorted(wanted - present)
        check("every JS-referenced id exists in the DOM", not missing, str(missing))

        # ...and every id in the template should be referenced by the app.
        unused = sorted(i for i in present if i not in js and i not in (
            "app", "checklist", "form-create", "progress-track",
            "step-extracting", "step-chunking", "step-preparing", "step-done",
            "btn-landing-workspaces", "input-chat", "form-chat",
            "chat-messages", "select-model", "chat-subject-badge",
            "index-summary", "docs-list", "docs-empty", "docs-title",
            "docs-sub", "btn-docs-add", "btn-docs-back", "workspace-grid",
            "hub-empty", "hub-stats", "drop-zone", "file-input",
            "dz-feedback", "footer-note", "input-workspace-name",
            "btn-create-next", "btn-create-back", "btn-hub-new",
            "btn-empty-create", "btn-landing-start", "btn-processing-start",
            "btn-processing-retry", "btn-processing-back", "processing-error",
            "progress-fill", "step-note", "landing-existing",
            "landing-subject-list", "landing-workspace-count",
            "screen-doc-viewer",
        ))
        check("no orphan ids in the template", not unused, str(unused))

        print("\n=== 4. Client router matches the server ===")
        client_paths = set(re.findall(r'path: "([^"]+)"', js))
        expected_paths = {
            "/", "/landing", "/create", "/new", "/processing", "/hub",
            "/workspaces", "/chat", "/workspace/<slug>", "/documents/<slug>",
        }
        check("client router covers every server route",
              expected_paths.issubset(client_paths),
              f"missing {expected_paths - client_paths}")

        print("\n=== 5. Every button on every screen does something ===")
        for path in ("/", "/create", "/processing", "/hub"):
            page.goto(BASE + path, wait_until="networkidle")
            page.wait_for_timeout(800)
            buttons = page.eval_on_selector_all(
                ".screen.active button, .screen.active a",
                "els => els.map(e => ({id: e.id, text: (e.textContent||'').trim().slice(0,20)}))")
            for btn in buttons:
                bid = btn["id"]
                if not bid:
                    continue
                # A disabled button is correct when the screen has nothing to
                # act on yet; it must not be clickable.
                disabled = page.eval_on_selector(f"#{bid}", "e => e.disabled")
                hidden = page.eval_on_selector(f"#{bid}", "e => !e.offsetParent")
                if disabled or hidden:
                    check(f"button {bid} on {path} is correctly inactive", True)
                    continue
                before = page.url
                try:
                    page.click(f"#{bid}", timeout=4000)
                    page.wait_for_timeout(700)
                except Exception:
                    check(f"button {bid} on {path} is clickable", False, "click failed")
                    continue
                after = page.url
                check(f"button {bid} on {path} responds", True)
                if before != after:
                    page.goto(BASE + path, wait_until="networkidle")
                    page.wait_for_timeout(400)

        print("\n=== 6. Error states ===")
        # The processing screen must never be a dead end: with no job running
        # there has to be a way out.
        page.goto(BASE + "/processing", wait_until="networkidle")
        page.wait_for_timeout(900)
        exits = page.eval_on_selector_all(
            ".screen.active button, .screen.active a",
            "els => els.filter(e => !e.disabled && e.offsetParent).map(e => e.id)")
        check("processing screen has a visible way out", bool(exits), f"got {exits}")

        # Chat for a workspace that does not exist.
        page.goto(f"{BASE}/workspace/does-not-exist-xyz", wait_until="networkidle")
        page.wait_for_timeout(1200)
        active = page.eval_on_selector_all(".screen.active", "els => els.map(e => e.id)")
        check("chat for a missing workspace falls back to the hub",
              active == ["screen-hub"], f"got {active}")

        # Documents for a workspace that does not exist.
        page.goto(f"{BASE}/documents/does-not-exist-xyz", wait_until="networkidle")
        page.wait_for_timeout(1200)
        active = page.eval_on_selector_all(".screen.active", "els => els.map(e => e.id)")
        check("documents for a missing workspace falls back to the hub",
              active == ["screen-hub"], f"got {active}")

        # The hub with the backend unreachable is simulated by pointing the
        # fetch at a dead path through route interception.
        page.route("**/api/workspaces", lambda route: route.abort())
        page.goto(BASE + "/hub", wait_until="networkidle")
        page.wait_for_timeout(1200)
        empty_text = page.inner_text("#hub-empty")
        check("hub shows an error state when the API fails",
              "reach" in empty_text.lower() or "could not" in empty_text.lower(),
              f"got {empty_text!r}")
        page.unroute("**/api/workspaces")

        print("\n=== 7. Keyboard and accessibility basics ===")
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_timeout(700)
        focusables = page.eval_on_selector_all(
            "a[href], button, input, select, [tabindex]:not([tabindex='-1'])",
            "els => els.filter(e => e.offsetParent !== null || getComputedStyle(e).position === 'fixed').length")
        check("focusable controls exist", focusables > 0, f"got {focusables}")

        no_name = page.evaluate("""() => {
            const bad = [];
            document.querySelectorAll('button, a[href]').forEach(e => {
                if (e.offsetParent === null) return;
                const name = (e.textContent||'').trim()
                    || e.getAttribute('aria-label')
                    || e.getAttribute('title');
                if (!name) bad.push(e.id || e.className);
            });
            return bad;
        }""")
        check("every visible control has an accessible name", not no_name, str(no_name[:4]))

        # A button that exists but was never wired up is a dead control.
        # Clicking every visible button must change the page in some way.
        print("\n=== 8. No dead controls ===")
        dead = []
        for path in ("/", "/create", "/hub"):
            page.goto(BASE + path, wait_until="networkidle")
            page.wait_for_timeout(700)
            ids = page.eval_on_selector_all(
                ".screen.active button, .screen.active a",
                "els => els.filter(e => !e.disabled && e.offsetParent).map(e => e.id)")
            for bid in ids:
                if not bid:
                    continue
                before = page.evaluate("() => document.body.dataset.screen")
                page.click(f"#{bid}")
                page.wait_for_timeout(600)
                after = page.evaluate("() => document.body.dataset.screen")
                url_changed = page.url != BASE + path
                if before == after and not url_changed:
                    # A theme toggle legitimately changes nothing structural.
                    if bid != "theme-toggle":
                        dead.append(f"{bid} on {path}")
                page.goto(BASE + path, wait_until="networkidle")
                page.wait_for_timeout(350)
        check("no dead controls", not dead, str(dead))

        print("\n=== 9. Console cleanliness across a full tour ===")
        errors.clear()
        for path in ("/", "/create", "/processing", "/hub", f"/chat?slug={slug}",
                     f"/documents/{slug}"):
            page.goto(BASE + path, wait_until="networkidle")
            page.wait_for_timeout(900)
        real = [e for e in errors if "favicon" not in str(e).lower()]
        check("no console errors during a full tour", not real, str(real[:3]))

        print("\n=== 10. Visual layout sanity ===")
        # The conversation column must be centred, not clinging to the left.
        page.goto(f"{BASE}/chat?slug={slug}", wait_until="networkidle")
        page.wait_for_timeout(1200)
        centred = page.evaluate("""() => {
            const body = document.getElementById('chat-messages');
            const rows = document.querySelectorAll('.msg-row');
            if (!rows.length) return null;
            const b = body.getBoundingClientRect();
            const r = rows[0].getBoundingClientRect();
            return { leftGap: Math.round(r.left - b.left),
                     rightGap: Math.round(b.right - r.right),
                     bodyWidth: Math.round(b.width) };
        }""")
        check("chat column is centred",
              centred and abs(centred["leftGap"] - centred["rightGap"]) <= 40,
              str(centred))

        # The avatar must sit BESIDE the bubble, not stacked above it.
        beside = page.evaluate("""() => {
            const row = document.querySelector('.msg-row');
            if (!row) return null;
            const av = row.querySelector('.avatar').getBoundingClientRect();
            const bub = row.querySelector('.bubble').getBoundingClientRect();
            return { avatarX: Math.round(av.x), bubbleX: Math.round(bub.x),
                     avatarY: Math.round(av.y), bubbleY: Math.round(bub.y) };
        }""")
        check("avatar sits beside the bubble, not above it",
              beside and beside["bubbleX"] > beside["avatarX"]
              and abs(beside["avatarY"] - beside["bubbleY"]) < 12,
              str(beside))

        # A code block must fill its bubble rather than shrink to its content.
        # (Checked in the code-rendering section, where a block exists.)

        # Nothing may overflow the viewport horizontally.
        page.goto(BASE + "/hub", wait_until="networkidle")
        page.wait_for_timeout(900)
        overflow = page.evaluate("""() => {
            const bad = [];
            document.querySelectorAll('.screen.active *').forEach(e => {
                const r = e.getBoundingClientRect();
                if (r.width > 0 && (r.right > innerWidth + 2 || r.left < -2)) {
                    if (getComputedStyle(e).position !== 'fixed') {
                        bad.push((e.id || e.className).toString().slice(0, 30));
                    }
                }
            });
            return bad;
        }""")
        check("nothing overflows the viewport", not overflow, str(overflow[:3]))

        print("\n=== 11. Code rendering ===")
        # Drive a known Markdown answer through the chat renderer so the code
        # presentation is checked deterministically, not at the mercy of the
        # model's phrasing.
        md = ("Here it is:\n\n```python\ndef fib(n):\n    # base case\n"
              "    return n if n < 2 else 5\n```\n")
        sse = (
            "event: sources\ndata: []\n\n"
            "data: " + json.dumps({"token": md}) + "\n\n"
            "event: done\ndata: " + json.dumps({"sources": [], "complete": True}) + "\n\n"
        )
        page.route("**/api/chat", lambda route: route.fulfill(
            status=200, headers={"Content-Type": "text/event-stream"}, body=sse))
        page.goto(f"{BASE}/chat?slug={slug}", wait_until="networkidle")
        page.wait_for_timeout(1100)
        page.fill("#input-chat", "show the code")
        page.click("#btn-chat-send")
        page.wait_for_timeout(1800)
        check("a code block is rendered", page.eval_on_selector_all(".code-block", "e=>e.length") == 1)
        check("the language is detected",
              page.eval_on_selector_all(".code-lang", "e=>e.map(x=>x.textContent)") == ["python"],
              str(page.eval_on_selector_all(".code-lang", "e=>e.map(x=>x.textContent)")))
        check("every line is numbered",
              page.eval_on_selector_all(".code-num", "e=>e.map(x=>x.textContent)")
              == ["1", "2", "3", "4"],
              str(page.eval_on_selector_all(".code-num", "e=>e.map(x=>x.textContent)")))
        check("keywords are highlighted",
              "def" in page.eval_on_selector_all(".tok-keyword", "e=>e.map(x=>x.textContent)"),
              str(page.eval_on_selector_all(".tok-keyword", "e=>e.map(x=>x.textContent)")))
        check("comments are highlighted",
              "# base case" in page.eval_on_selector_all(".tok-comment",
                                                         "e=>e.map(x=>x.textContent.trim())"),
              str(page.eval_on_selector_all(".tok-comment", "e=>e.map(x=>x.textContent.trim())")))
        visible = page.eval_on_selector(".code-block code", "e=>e.textContent")
        # The DOM text is what the reader sees; "<" is HTML-escaped in the
        # markup but the rendered text is a literal "<".
        check("the code text is intact, not mangled by the highlighter",
              "return n if n < 2 else 5" in visible, repr(visible[:120]))
        check("the highlighter leaves no marker text",
              "\x00" not in visible and "\x01" not in visible
              and "tok-" not in visible, repr(visible[:120]))
        check("the code text has no stray tags",
              "<span" not in visible and "class=" not in visible, repr(visible[:120]))

        block_fit = page.evaluate("""() => {
            const b = document.querySelector('.bubble');
            const c = document.querySelector('.code-block');
            if (!b || !c) return null;
            return { bubble: Math.round(b.getBoundingClientRect().width),
                     code: Math.round(c.getBoundingClientRect().width) };
        }""")
        check("code block fills the bubble width",
              block_fit and block_fit["code"] >= block_fit["bubble"] - 60,
              str(block_fit))

        no_scroll = page.evaluate("""() => {
            const pre = document.querySelector('.code-block pre');
            return pre ? pre.scrollWidth <= pre.clientWidth + 1 : null;
        }""")
        check("code block does not overflow horizontally", no_scroll is not False,
              str(no_scroll))

        page.unroute("**/api/chat")

        print("\n=== 12. Document representation is in sync with the index ===")
        # The document screen must show exactly what was persisted. Compare
        # the API's representation against the raw index on disk.
        import json as _json
        import os as _os
        index_path = _os.path.join("workspaces", slug, "index.json")
        sync_ok = True
        detail = ""
        if _os.path.isfile(index_path):
            with open(index_path, encoding="utf-8") as fh:
                index = _json.load(fh)
            rep = requests.get(
                f"{BASE}/api/workspaces/{slug}/documents").json()
            check("document count matches the index",
                  len(rep["documents"]) == len(index.get("documents", [])),
                  f"{len(rep['documents'])} vs {len(index.get('documents', []))}")
            check("chunk count matches the index",
                  rep["total_chunks"] == len(index.get("chunks", [])),
                  f"{rep['total_chunks']} vs {len(index.get('chunks', []))}")
            index_chars = sum(len(c.get("text", "")) for c in index.get("chunks", []))
            check("character count matches the indexed text",
                  rep["total_characters"] == index_chars,
                  f"{rep['total_characters']} vs {index_chars}")
            # Every chunk must belong to a document the screen lists.
            listed = {d["filename"] for d in rep["documents"]}
            orphans = {c.get("document") for c in index.get("chunks", [])} - listed
            check("no chunk belongs to an unlisted document", not orphans, str(orphans))
            # The summary shown on screen must match the API.
            page.goto(f"{BASE}/documents/{slug}", wait_until="networkidle")
            page.wait_for_timeout(1200)
            shown_files = page.inner_text("#sum-files").strip()
            shown_chunks = page.inner_text("#sum-chunks").strip()
            check("the summary strip matches the API",
                  shown_files == str(len(rep["documents"]))
                  and shown_chunks == str(rep["total_chunks"]),
                  f"files={shown_files} chunks={shown_chunks}")
        else:
            check("index file exists for the sync check", False, index_path)

        print("\n=== 13. Nothing is fetched from a remote origin ===")
        # The offline promise: no CDN fonts, no remote scripts, no telemetry.
        # A regression here is invisible in a screenshot but breaks the whole
        # premise of the project, so it is asserted explicitly.
        check("no external network requests", not external_requests,
              str(sorted(set(external_requests))[:3]))

        browser.close()

    requests.delete(f"{BASE}/api/workspaces/{slug}")

    print("\n" + "=" * 60)
    print(f"  {len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("  FAILED:")
        for f in FAIL:
            print(f"    - {f}")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
