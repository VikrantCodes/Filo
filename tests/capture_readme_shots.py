"""Capture the README screenshots for Filo.

Drives the real UI in Chromium across every screen, in both themes, at desktop
and mobile widths, and writes the images into `docs/ui/`.

Seed the demo workspaces first (tests/seed_demo.py), then run this with the
server already listening:

    python3.11 tests/seed_demo.py
    python3.11 tests/capture_readme_shots.py
"""

from __future__ import annotations

import json
import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get("FILO_TEST_BASE", "http://127.0.0.1:5000")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = os.path.join(ROOT, "docs", "ui")

DESKTOP = {"width": 1440, "height": 900}
MOBILE = {"width": 390, "height": 844}

# A realistic answer so the chat screenshot shows what Filo actually renders:
# a prose lead-in, a fenced code block with line numbers, and citations.
ANSWER_MD = """Here is the tokenizer from your notes (p. 1):

```python
def scan(source: str) -> list[Token]:
    tokens: list[Token] = []
    i = 0
    while i < len(source):
        ch = source[i]
        if ch.isalpha() or ch == "_":
            start = i
            while i < len(source) and (source[i].isalnum() or source[i] == "_"):
                i += 1
            word = source[start:i]
            kind = "KEYWORD" if word in KEYWORDS else "ID"
            tokens.append(Token(kind, word, line))
            continue
    return tokens
```

The notes describe this as **maximal munch**: when two rules match at the
same position, the longer match wins (p. 2)."""

SSE = (
    "event: sources\ndata: " + json.dumps([
        {"document": "compiler-notes.md", "page": 1, "score": 0.71,
         "text": "The lexical analyser is the first phase of a compiler. It converts a raw character stream into a sequence of tokens."},
        {"document": "lexer.py", "page": 1, "score": 0.66,
         "text": "def scan(source: str) -> list[Token]: tokens: list[Token] = []"},
        {"document": "compiler-notes.md", "page": 2, "score": 0.61,
         "text": "Most lexical rules are regular, so they can be written as regular expressions."},
    ]) + "\n\n"
    + "data: " + json.dumps({"token": ANSWER_MD}) + "\n\n"
    + "event: done\ndata: " + json.dumps({
        "sources": [
            {"document": "compiler-notes.md", "page": 1, "score": 0.71,
             "text": "The lexical analyser is the first phase of a compiler."},
            {"document": "lexer.py", "page": 1, "score": 0.66,
             "text": "def scan(source: str) -> list[Token]:"},
            {"document": "compiler-notes.md", "page": 2, "score": 0.61,
             "text": "Most lexical rules are regular."},
        ], "complete": True}) + "\n\n"
)


def set_theme(page, theme: str) -> None:
    page.evaluate(
        "t => { localStorage.setItem('filo-theme', t);"
        " document.documentElement.setAttribute('data-theme', t); }",
        theme,
    )
    page.wait_for_timeout(350)


def shot(page, name: str, full: bool = True) -> None:
    path = os.path.join(SHOTS, name)
    page.screenshot(path=path, full_page=full)
    print(f"  wrote {os.path.relpath(path, ROOT)}")


def slug_for(page, subject: str) -> str:
    return page.evaluate(
        """async (subject) => {
            const r = await fetch('/api/workspaces');
            const d = await r.json();
            const ws = d.workspaces.find(w => w.subject_name === subject);
            return ws ? ws.slug : '';
        }""",
        subject,
    )


def capture(browser) -> None:
    errors: list[str] = []

    # ---------------------------------------------------------------- desktop
    page = browser.new_page(viewport=DESKTOP)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    # 1. Landing — light and dark
    page.goto(BASE, wait_until="networkidle")
    page.wait_for_timeout(900)
    set_theme(page, "light")
    shot(page, "landing-light.png")
    set_theme(page, "dark")
    shot(page, "landing-dark.png")
    set_theme(page, "light")

    # 2. Create workspace — empty, then filled
    page.goto(f"{BASE}/create", wait_until="networkidle")
    page.wait_for_timeout(700)
    shot(page, "create-empty.png")
    page.fill("#input-workspace-name", "Compiler Design")
    page.set_input_files("#file-input", {
        "name": "compiler-notes.md", "mimeType": "text/markdown",
        "buffer": b"# Compiler Design\n\n## Module 1: Lexical Analysis\n\n"
                  b"The lexical analyser converts a character stream into tokens.\n",
    })
    page.wait_for_timeout(600)
    shot(page, "create-filled.png")

    # 3. Processing — mid-index
    page.goto(f"{BASE}/processing", wait_until="networkidle")
    page.wait_for_timeout(700)
    shot(page, "processing.png")

    # 4. Hub
    page.goto(f"{BASE}/hub", wait_until="networkidle")
    page.wait_for_timeout(900)
    shot(page, "hub-light.png")
    set_theme(page, "dark")
    shot(page, "hub-dark.png")
    set_theme(page, "light")

    # 5. Documents — collapsed and expanded
    cd = slug_for(page, "Compiler Design")
    page.goto(f"{BASE}/documents/{cd}", wait_until="networkidle")
    page.wait_for_timeout(1100)
    shot(page, "documents.png")
    try:
        page.click(".file-pages summary")
        page.wait_for_timeout(700)
        shot(page, "documents-open.png")
    except Exception as exc:  # noqa: BLE001
        print(f"  (page map not expandable: {exc})")
    set_theme(page, "dark")
    shot(page, "documents-dark.png")
    set_theme(page, "light")

    # 6. Chat — welcome, then a full answer with citations
    page.route("**/api/chat", lambda route: route.fulfill(
        status=200, headers={"Content-Type": "text/event-stream"}, body=SSE))
    page.goto(f"{BASE}/chat?slug={cd}", wait_until="networkidle")
    page.wait_for_timeout(1100)
    shot(page, "chat-welcome.png")
    page.fill("#input-chat", "show me the tokenizer")
    page.click("#btn-chat-send")
    page.wait_for_timeout(2200)
    shot(page, "chat-answer-light.png")
    set_theme(page, "dark")
    shot(page, "chat-answer-dark.png")
    set_theme(page, "light")
    page.unroute("**/api/chat")
    page.close()

    # ----------------------------------------------------------------- mobile
    mpage = browser.new_page(viewport=MOBILE)
    mpage.on("pageerror", lambda e: errors.append(str(e)))

    mpage.goto(BASE, wait_until="networkidle")
    mpage.wait_for_timeout(900)
    set_theme(mpage, "light")
    shot(mpage, "mobile-landing.png")

    mpage.goto(f"{BASE}/hub", wait_until="networkidle")
    mpage.wait_for_timeout(900)
    shot(mpage, "mobile-hub.png")

    mpage.route("**/api/chat", lambda route: route.fulfill(
        status=200, headers={"Content-Type": "text/event-stream"}, body=SSE))
    mpage.goto(f"{BASE}/chat?slug={cd}", wait_until="networkidle")
    mpage.wait_for_timeout(1000)
    mpage.fill("#input-chat", "show me the tokenizer")
    mpage.click("#btn-chat-send")
    mpage.wait_for_timeout(2200)
    shot(mpage, "mobile-chat.png")
    mpage.unroute("**/api/chat")
    mpage.close()

    real = [e for e in errors if "favicon" not in str(e).lower()]
    if real:
        print(f"\n  WARNING: {len(real)} console/page errors:")
        for e in real[:5]:
            print(f"    - {e}")


def main() -> int:
    os.makedirs(SHOTS, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        capture(browser)
        browser.close()
    print(f"\nScreenshots in {os.path.relpath(SHOTS, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
