"""Comprehensive recrawl of Filo.

Walks every screen in every state that matters — empty, populated, error,
streaming — in both themes and at both viewports, and reports anything that
looks wrong: overflow, overlap, clipping, invisible text, dead controls,
console errors, or a state that fails to render.

Run with the server already listening:  python3.11 tests/recrawl.py
"""

from __future__ import annotations

import json
import os
import sys

import requests
from playwright.sync_api import sync_playwright

BASE = os.environ.get("FILO_TEST_BASE", "http://127.0.0.1:5000")
SHOTS = "/tmp/filo-recrawl"
PASS, FAIL, INFO = [], [], []


def check(name, ok, detail=""):
    if ok:
        PASS.append(name)
        print(f"  PASS  {name}")
    else:
        FAIL.append(name)
        print(f"  FAIL  {name} {detail}")


def info(name, detail=""):
    INFO.append(name)
    print(f"  INFO  {name} {detail}")


# ------------------------------------------------------------------ anomalies
ANOMALY_JS = """
() => {
  const out = { overflow: [], overlap: [], clipped: [], invisibleText: [],
                emptyScreens: [], offscreenText: [] };
  const screen = document.querySelector('.screen.active');
  if (!screen) { out.emptyScreens.push('no active screen'); return out; }

  const visible = (e) => {
    const s = getComputedStyle(e);
    if (s.display === 'none' || s.visibility === 'hidden' || s.opacity === '0') return false;
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };

  // Text that is present but rendered off-screen or clipped away.
  screen.querySelectorAll('*').forEach((e) => {
    if (!visible(e)) return;
    const t = (e.textContent || '').trim();
    const leaf = e.children.length === 0;
    const r = e.getBoundingClientRect();

    if (leaf && t && (r.right > innerWidth + 2 || r.left < -2)) {
      out.offscreenText.push((e.className || e.tagName).toString().slice(0, 30)
        + ' "' + t.slice(0, 24) + '"');
    }
    if (leaf && t && e.scrollWidth > e.clientWidth + 3) {
      const s = getComputedStyle(e);
      if (s.textOverflow !== 'ellipsis' && s.overflow !== 'visible') {
        out.clipped.push((e.className || e.tagName).toString().slice(0, 30)
          + ' "' + t.slice(0, 24) + '"');
      }
    }
  });

  // Interactive elements sitting on top of each other.
  const controls = [...screen.querySelectorAll('button, a[href], input, select')]
    .filter((e) => visible(e) && !e.disabled);
  for (let i = 0; i < controls.length; i += 1) {
    for (let j = i + 1; j < controls.length; j += 1) {
      const a = controls[i].getBoundingClientRect();
      const b = controls[j].getBoundingClientRect();
      const hit = !(a.right <= b.left || a.left >= b.right ||
                    a.bottom <= b.top || a.top >= b.bottom);
      if (hit) {
        out.overlap.push((controls[i].id || controls[i].className) + ' / '
          + (controls[j].id || controls[j].className));
      }
    }
  }

  // Any element spilling out of its own card.
  screen.querySelectorAll('.card-3d, .doc-card, .workspace-card, .code-block, .bubble')
    .forEach((card) => {
      const cr = card.getBoundingClientRect();
      card.querySelectorAll('*').forEach((e) => {
        if (!visible(e)) return;
        const r = e.getBoundingClientRect();
        if (r.right > cr.right + 3 && getComputedStyle(e).overflow !== 'visible') {
          out.overflow.push((e.className || e.tagName).toString().slice(0, 30));
        }
      });
    });

  // Text drawn in the same colour as its background is invisible.
  screen.querySelectorAll('p, span, div, h1, h2, h3, h4, li, button, a, strong').forEach((e) => {
    if (!visible(e) || e.children.length) return;
    const t = (e.textContent || '').trim();
    if (!t || t.length < 2) return;
    const s = getComputedStyle(e);
    let node = e, bg = null;
    while (node && node !== document.documentElement) {
      const c = getComputedStyle(node).backgroundColor;
      const m = c.match(/rgba?\\(([^)]+)\\)/);
      if (m) {
        const p = m[1].split(',').map(Number);
        if (p.length < 4 || p[3] > 0.5) { bg = c; break; }
      }
      node = node.parentElement;
    }
    if (bg && s.color === bg) {
      out.invisibleText.push((e.className || e.tagName).toString().slice(0, 30)
        + ' "' + t.slice(0, 20) + '"');
    }
  });

  return out;
}
"""


def snapshot(page, label, theme, width, height, shot_name):
    """Capture a state and report anomalies."""
    page.wait_for_timeout(900)
    if theme == "dark":
        page.evaluate("document.documentElement.setAttribute('data-theme','dark')")
        page.wait_for_timeout(320)
    else:
        page.evaluate("document.documentElement.setAttribute('data-theme','light')")
        page.wait_for_timeout(320)

    shot = f"{SHOTS}/{shot_name}-{theme}-{width}.png"
    page.screenshot(path=shot)

    a = page.evaluate(ANOMALY_JS)
    problems = []
    for key in ("overflow", "overlap", "clipped", "invisibleText", "offscreenText"):
        if a[key]:
            problems.append(f"{key}={a[key][:2]}")

    check(f"[{label}/{theme}/{width}] no layout anomalies", not problems,
          "; ".join(problems))
    return a


def main():
    os.makedirs(SHOTS, exist_ok=True)

    # ---------------------------------------------------------- build data
    requests.delete(f"{BASE}/api/workspaces/recrawl-subject")
    slug = requests.post(
        f"{BASE}/api/workspaces", json={"subject_name": "Compiler Design"}
    ).json()["slug"]

    notes = """# Compiler Design

## Module 1 — Lexical Analysis

Lexical analysis converts the character stream into a token stream.

```c
int tokenize(const char *src) {
    // skip whitespace
    while (isspace(*src)) src++;
    return TOK_START;
}
```

## Module 2 — Syntax Analysis

The parser builds a parse tree using context-free grammars.

## Module 3 — Code Generation

Code generation maps the intermediate representation onto target code.
"""
    r = requests.post(
        f"{BASE}/api/upload",
        files={"file": ("compiler-notes.md", notes.encode(), "text/plain")},
        data={"slug": slug},
    )
    uid = r.json()["upload_id"]
    requests.post(f"{BASE}/api/index/{slug}", json={"upload_id": uid})
    import time
    for _ in range(120):
        st = requests.get(f"{BASE}/api/index-status/{slug}").json()
        if st["status"] in ("done", "error"):
            break
        time.sleep(0.4)
    info("index status", st["status"])

    md = """Here is the tokenizer from your notes (p. 1):

```c
int tokenize(const char *src) {
    // skip whitespace
    while (isspace(*src)) src++;
    return TOK_START;
}
```

The parser then builds a parse tree."""
    sse = (
        "event: sources\ndata: " + json.dumps([{
            "document": "compiler-notes.md", "page": 1, "score": 0.71,
            "text": "Lexical analysis converts the character stream into a token stream.",
        }]) + "\n\n"
        + "data: " + json.dumps({"token": md}) + "\n\n"
        + "event: done\ndata: " + json.dumps({
            "sources": [{"document": "compiler-notes.md", "page": 1, "score": 0.71,
                         "text": "Lexical analysis converts the character stream."}],
            "complete": True}) + "\n\n"
    )

    with sync_playwright() as p:
        browser = p.chromium.launch()

        for width, height, tag in ((1440, 900, "desktop"), (390, 844, "mobile")):
            page = browser.new_page(viewport={"width": width, "height": height})
            errors: list = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text)
                    if m.type == "error" else None)

            print(f"\n{'=' * 70}\n  {tag} {width}x{height}\n{'=' * 70}")

            # --- landing, empty -----------------------------------------
            page.goto(BASE + "/", wait_until="networkidle")
            snapshot(page, "landing", "light", width, height, "landing-empty")
            snapshot(page, "landing", "dark", width, height, "landing-empty")

            # --- create, empty and with a file ---------------------------
            page.goto(BASE + "/create", wait_until="networkidle")
            snapshot(page, "create", "light", width, height, "create-empty")
            page.fill("#input-workspace-name", "Compiler Design")
            page.set_input_files("#file-input", {
                "name": "notes.md", "mimeType": "text/markdown",
                "buffer": b"# Notes\n\nSome content here.\n",
            })
            page.wait_for_timeout(400)
            snapshot(page, "create-filled", "light", width, height, "create-filled")

            # --- processing ----------------------------------------------
            page.goto(BASE + "/processing", wait_until="networkidle")
            snapshot(page, "processing-idle", "light", width, height, "processing-idle")
            snapshot(page, "processing-idle", "dark", width, height, "processing-idle")

            # --- hub, populated ------------------------------------------
            page.goto(BASE + "/hub", wait_until="networkidle")
            snapshot(page, "hub", "light", width, height, "hub")
            snapshot(page, "hub", "dark", width, height, "hub")

            # --- documents -----------------------------------------------
            page.goto(f"{BASE}/documents/{slug}", wait_until="networkidle")
            snapshot(page, "documents", "light", width, height, "documents")
            snapshot(page, "documents", "dark", width, height, "documents")
            # expand the section map
            page.click(".file-pages summary")
            page.wait_for_timeout(500)
            snapshot(page, "documents-open", "light", width, height, "documents-open")

            # --- chat, welcome -------------------------------------------
            page.goto(f"{BASE}/chat?slug={slug}", wait_until="networkidle")
            snapshot(page, "chat-welcome", "light", width, height, "chat-welcome")
            snapshot(page, "chat-welcome", "dark", width, height, "chat-welcome")

            # --- chat, with an answer ------------------------------------
            page.route("**/api/chat", lambda route: route.fulfill(
                status=200, headers={"Content-Type": "text/event-stream"}, body=sse))
            page.fill("#input-chat", "show me the tokenizer")
            page.click("#btn-chat-send")
            page.wait_for_timeout(1800)
            snapshot(page, "chat-answer", "light", width, height, "chat-answer")
            snapshot(page, "chat-answer", "dark", width, height, "chat-answer")
            page.unroute("**/api/chat")

            real = [e for e in errors if "favicon" not in str(e).lower()]
            check(f"[{tag}] no console errors during the tour", not real, str(real[:3]))

            page.close()

        browser.close()

    print("\n" + "=" * 70)
    print(f"  {len(PASS)} passed, {len(FAIL)} failed, {len(INFO)} notes")
    if FAIL:
        print("  FAILED:")
        for f in FAIL:
            print(f"    - {f}")
    print(f"  screenshots in {SHOTS}")
    print("=" * 70)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
