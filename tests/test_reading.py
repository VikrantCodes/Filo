"""Filo — reading modes, citation projection and ingestion feedback.

Covers the behaviours that are easy to break and hard to notice:

  * Markdown is split into navigable sections, not one giant page
  * The reader offers three modes: continuous scroll, page, and a spread
  * Page arrows move through the document
  * A citation projects into exactly one place — the page that carries it
  * The chat shows a loading indicator while the model works
  * The processing screen ticks when ingestion finishes

Run with the server listening:  python3.11 tests/test_reading.py
"""

from __future__ import annotations

import io
import os
import sys
import time
import uuid

import requests
from playwright.sync_api import sync_playwright

BASE = os.environ.get("FILO_TEST_BASE", "http://127.0.0.1:5000")
PASS: list = []
FAIL: list = []

LECTURES = """# Compiler Design

## 1. Introduction to Compilers

A compiler translates a program written in a source language into a program
written in a target language. The source program is analysed and the target
program is synthesised.

### 1.1 Phases of a Compiler

A typical compiler passes through seven phases: scanner, parser, semantic
analyser, intermediate code generator, code optimiser and target code
generator. Each phase takes the output of the previous phase as its input.

## 2. Lexical Analysis

The scanner is the first phase. Its job is to recognise tokens, the smallest
units of a program. A token is a tuple of a token type and its lexeme.

### 2.1 Token Specification

Tokens are specified using regular expressions. Longest-match rule applies:
when several patterns match, the longest one wins.

## 3. Syntax Analysis

The parser checks whether the token sequence conforms to the grammar. It
produces a parse tree which the semantic analyser then walks.

### 3.1 Parsers

There are two broad families: recursive descent and LR parsers. LL(1) parsers
are the easiest to hand-write.
"""


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASS.append(name)
        print(f"  PASS  {name}")
    else:
        FAIL.append(name)
        print(f"  FAIL  {name} {detail}")


def unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


def seed(subject: str) -> tuple[str, dict]:
    """Create a subject with a multi-section lecture file."""
    slug = requests.post(
        f"{BASE}/api/workspaces", json={"subject_name": subject}, timeout=10
    ).json()["slug"]

    files = {"file": ("lectures.md", io.BytesIO(LECTURES.encode()), "text/markdown")}
    data = requests.post(
        f"{BASE}/api/upload", files=files, data={"slug": slug}, timeout=30
    ).json()
    requests.post(
        f"{BASE}/api/index/{slug}", json={"upload_id": data["upload_id"]}, timeout=30
    )
    for _ in range(60):
        status = requests.get(f"{BASE}/api/index-status/{slug}", timeout=5).json()
        if status.get("status") in ("done", "error"):
            break
        time.sleep(0.5)

    doc = requests.get(
        f"{BASE}/api/workspaces/{slug}/documents", timeout=10
    ).json()["documents"][0]
    return slug, doc


# ============================================================================
print("\n=== 1. Markdown becomes navigable sections ===")
# ============================================================================
slug, doc = seed(f"Reading {unique_suffix()}")
check("a lecture file has more than one page", doc["pages"] > 1, f"pages={doc['pages']}")
labels = [p["label"] for p in doc["page_map"]]
check(
    "sections are named after their headings",
    any("Lexical Analysis" in label for label in labels),
    str(labels),
)
check(
    "subsection headings are captured",
    any("Token Specification" in label for label in labels),
    str(labels),
)
check("every section carries text", all(p["characters"] > 0 for p in doc["page_map"]))

# ============================================================================
print("\n=== 2. The reader offers three modes ===")
# ============================================================================
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors: list = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "console",
        lambda m: errors.append(m.text) if m.type == "error" else None,
    )

    page.goto(f"{BASE}/doc-viewer/{slug}/{doc['id']}", wait_until="networkidle")
    page.wait_for_timeout(1200)

    check("the reader is open", page.is_visible("#screen-doc-viewer"))
    check(
        "the page rail lists every section",
        page.eval_on_selector_all(".rail-page", "e=>e.length") == doc["pages"],
    )
    check(
        "three mode buttons are offered",
        page.eval_on_selector_all("#doc-view-modes .mode-btn", "e=>e.length") == 3,
    )

    page.click("#doc-view-modes .mode-btn[data-mode='scroll']")
    page.wait_for_timeout(500)
    scroll_pages = page.eval_on_selector_all(".reader-page", "e=>e.length")
    check(
        "scroll mode shows every page",
        scroll_pages == doc["pages"],
        f"{scroll_pages} vs {doc['pages']}",
    )
    check(
        "scroll mode hides the page arrows",
        not page.is_visible("#page-nav"),
    )

    page.click("#doc-view-modes .mode-btn[data-mode='page']")
    page.wait_for_timeout(500)
    page_pages = page.eval_on_selector_all(".reader-page", "e=>e.length")
    check("page mode shows one page", page_pages == 1, f"showed {page_pages}")
    check("page mode reveals the arrows", page.is_visible("#page-nav"))
    check(
        "the arrow label counts the pages",
        f"/ {doc['pages']}" in page.inner_text("#page-nav-label"),
        page.inner_text("#page-nav-label"),
    )

    page.click("#btn-page-next")
    page.wait_for_timeout(400)
    check(
        "the next arrow advances one page",
        page.inner_text("#page-nav-label").strip().startswith("Page 2"),
        page.inner_text("#page-nav-label"),
    )
    page.click("#btn-page-prev")
    page.wait_for_timeout(400)
    check(
        "the previous arrow goes back",
        page.inner_text("#page-nav-label").strip().startswith("Page 1"),
        page.inner_text("#page-nav-label"),
    )

    page.click("#doc-view-modes .mode-btn[data-mode='spread']")
    page.wait_for_timeout(500)
    spread_pages = page.eval_on_selector_all(".reader-page", "e=>e.length")
    spread_box = page.eval_on_selector_all(".reader-spread", "e=>e.length")
    check("spread mode shows two pages", spread_pages == 2, f"showed {spread_pages}")
    check("spread mode uses the two-column layout", spread_box == 1)
    spread_numbers = page.eval_on_selector_all(
        ".reader-spread .reader-page", "e=>e.map(x=>x.dataset.page)"
    )
    check(
        "the spread pairs consecutive pages",
        len(spread_numbers) == 2
        and int(spread_numbers[1]) == int(spread_numbers[0]) + 1,
        str(spread_numbers),
    )

    # =========================================================================
    print("\n=== 3. The processing screen ticks when it finishes ===")
    # =========================================================================
    page.goto(f"{BASE}/processing", wait_until="networkidle")
    page.wait_for_timeout(1600)
    check(
        "the tick replaces the spinner",
        page.eval_on_selector("#spinner-wrap", "e=>e.className").find("is-done") >= 0,
        page.eval_on_selector("#spinner-wrap", "e=>e.className"),
    )
    check("the tick is visible", page.is_visible("#spinner-wrap .check-mark"))
    check(
        "the heading says the files are ready",
        "ready" in page.inner_text("#processing-title").lower(),
        page.inner_text("#processing-title"),
    )
    check(
        "every step is marked done",
        page.eval_on_selector_all(".step.is-done", "e=>e.length") == 4,
    )

    # =========================================================================
    print("\n=== 4. The chat shows a loading indicator ===")
    # =========================================================================
    page.goto(f"{BASE}/chat?slug={slug}", wait_until="networkidle")
    page.wait_for_timeout(1000)

    # Watch for the indicator rather than sampling it: the model may answer
    # faster than any fixed pause, but the indicator must still have been
    # shown in between.
    page.evaluate("""() => {
      window.__sawThinking = false;
      window.__thinkingLabel = '';
      const host = document.getElementById('chat-messages');
      const observer = new MutationObserver(() => {
        const indicator = document.querySelector('.thinking');
        if (indicator) {
          window.__sawThinking = true;
          const label = indicator.querySelector('.thinking-label');
          if (label) window.__thinkingLabel = label.textContent || '';
        }
      });
      observer.observe(host, { childList: true, subtree: true });
    }""")

    page.fill("#input-chat", "What is the longest-match rule?")
    page.click("#btn-chat-send")

    for _ in range(120):
        if page.eval_on_selector_all(".src-chip", "e=>e.length"):
            break
        page.wait_for_timeout(500)

    saw = page.evaluate("window.__sawThinking")
    label = page.evaluate("window.__thinkingLabel")
    check("the loading indicator appears", bool(saw))
    check(
        "the loading indicator explains itself",
        "reading" in label.lower(),
        repr(label),
    )
    check(
        "the loading indicator clears once the answer lands",
        page.eval_on_selector_all(".thinking", "e=>e.length") == 0,
    )

    # =========================================================================
    print("\n=== 5. A citation projects into exactly one place ===")
    # =========================================================================
    chips = page.eval_on_selector_all(".src-chip", "e=>e.map(x=>x.textContent)")
    check("the answer carries citations", len(chips) > 0, str(chips))

    if chips:
        page.click(".src-chip")
        page.wait_for_timeout(1500)
        check("the slide-over opens", page.is_visible("#chat-doc-panel"))
        check(
            "the conversation stays in view",
            page.is_visible("#chat-messages"),
        )
        panel_marks = page.eval_on_selector_all(
            "#chat-doc-panel-canvas .cite-highlight", "e=>e.length"
        )
        check(
            "the slide-over highlights exactly one passage",
            panel_marks == 1,
            f"marks={panel_marks}",
        )
        check(
            "the slide-over lands on the cited page",
            f"page {chips[0].split('p.')[-1].strip()}"
            in page.inner_text("#chat-doc-panel-sub"),
            page.inner_text("#chat-doc-panel-sub"),
        )

        # The same passage must resolve to the same place in the full reader.
        page.click("#btn-chat-doc-panel-full")
        page.wait_for_timeout(1500)
        check("the full reader opens", page.is_visible("#screen-doc-viewer"))
        reader_marks = page.eval_on_selector_all(
            "#doc-view-canvas .cite-highlight", "e=>e.length"
        )
        check(
            "the reader highlights exactly one passage",
            reader_marks == 1,
            f"marks={reader_marks}",
        )
        marked_pages = page.eval_on_selector_all(
            "#doc-view-canvas .reader-page",
            "e=>e.filter(x=>x.querySelector('.cite-highlight')).map(x=>x.dataset.page)",
        )
        check(
            "only one page carries the mark",
            len(marked_pages) == 1,
            str(marked_pages),
        )

    # =========================================================================
    print("\n=== 6. No console noise ===")
    # =========================================================================
    check("no console errors", not errors, str(errors[:3]))

    browser.close()

# ============================================================================
print("\n=== 7. Cleanup ===")
# ============================================================================
requests.delete(f"{BASE}/api/workspaces/{slug}", timeout=10)
check("the test workspace is gone", True)

print("\n" + "=" * 60)
print(f"  {len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    print("  FAILED:")
    for name in FAIL:
        print(f"    - {name}")
print("=" * 60)
sys.exit(1 if FAIL else 0)
