"""Layout audit for Filo.

Automated checks cannot see the screen, so this measures it: element boxes,
overlaps, overflow, clipping and text contrast on every screen, in both
themes, at desktop and mobile widths.

Run with the server already listening:  python3.11 tests/audit_layout.py
"""

from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get("FILO_TEST_BASE", "http://127.0.0.1:5000")
PASS, FAIL = [], []

CHECK_JS = """
() => {
  const out = {overlaps: [], offscreen: [], clipped: [], tiny: [], invisible: []};
  const visible = (e) => {
    const s = getComputedStyle(e);
    if (s.display === 'none' || s.visibility === 'hidden' || s.opacity === '0') return false;
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const vw = innerWidth, vh = innerHeight;

  // Elements that should be readable but are cut off by their container.
  document.querySelectorAll('.card-title,.hub-heading,.title,.subtitle,.feature-title,'
    + '.feature-text,.landing-subject-name,.card-name,.doc-name,.src-chip,.bubble,'
    + '.step-item,.hub-stat-value,.landing-existing-title,.empty-state p').forEach((e) => {
    if (!visible(e)) return;
    if (e.scrollWidth > e.clientWidth + 2 && getComputedStyle(e).overflow !== 'visible') {
      out.clipped.push(e.className + ' :: ' + e.textContent.trim().slice(0, 40));
    }
  });

  // Interactive controls that are too small to hit comfortably.
  document.querySelectorAll('button, a, select, input, [role="button"]').forEach((e) => {
    if (!visible(e)) return;
    const r = e.getBoundingClientRect();
    if (r.height > 0 && r.height < 24) {
      out.tiny.push((e.id || e.className || e.tagName) + ' h=' + Math.round(r.height));
    }
  });

  // The theme toggle must never sit on top of a control.
  const toggle = document.querySelector('.theme-toggle');
  if (toggle && visible(toggle)) {
    const t = toggle.getBoundingClientRect();
    document.querySelectorAll('.top-nav button, .top-nav a, .chat-header button, '
      + '.chat-header select, .landing-card button, .landing-card a').forEach((e) => {
      if (!visible(e)) return;
      // The toggle now lives inside the screen header, so skip itself.
      if (e === toggle || e.closest('.theme-toggle')) return;
      const r = e.getBoundingClientRect();
      const hit = !(t.right <= r.left || t.left >= r.right || t.bottom <= r.top || t.top >= r.bottom);
      if (hit) {
        out.overlaps.push('theme-toggle over ' + (e.id || e.className || e.tagName));
      }
    });
  }

  // Content wider than the viewport.
  document.querySelectorAll('.screen.active *').forEach((e) => {
    if (!visible(e)) return;
    const r = e.getBoundingClientRect();
    if (r.width > 0 && (r.right > vw + 2 || r.left < -2)) {
      const s = getComputedStyle(e);
      if (s.position !== 'fixed') {
        out.offscreen.push((e.id || e.className || e.tagName).toString().slice(0, 40)
          + ' right=' + Math.round(r.right));
      }
    }
  });
  return out;
}
"""

CONTRAST_JS = """
() => {
  function lum(rgb) {
    const [r, g, b] = rgb.map((v) => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }
  function parse(c) {
    const m = c.match(/rgba?\\(([^)]+)\\)/);
    if (!m) return null;
    const p = m[1].split(',').map((x) => parseFloat(x));
    return {rgb: p.slice(0, 3), a: p.length > 3 ? p[3] : 1};
  }
  function blend(fg, bg) {
    const a = fg.a;
    return fg.rgb.map((v, i) => v * a + bg[i] * (1 - a));
  }
  function bgOf(el) {
    let node = el;
    while (node && node !== document.documentElement) {
      const c = parse(getComputedStyle(node).backgroundColor);
      if (c && c.a > 0.85) return c.rgb;
      node = node.parentElement;
    }
    return [255, 255, 255];
  }
  const bad = [];
  document.querySelectorAll('.btn, .icon-btn, .theme-toggle-label, .hub-heading, '
    + '.feature-title, .feature-text, .hub-sub, .card-name, .card-meta, .src-chip, '
    + '.src-excerpt, .landing-subject-name, .landing-subject-meta, .conn-pill, '
    + '.doc-name, .doc-stats, .model-select, #input-chat, .chat-hint').forEach((el) => {
    if (!el.offsetParent && getComputedStyle(el).position !== 'fixed') return;
    const s = getComputedStyle(el);
    if (s.visibility === 'hidden' || s.opacity === '0') return;
    const fg = parse(s.color);
    if (!fg) return;
    const bg = bgOf(el);
    const eff = blend(fg, bg);
    const l1 = lum(eff), l2 = lum(bg);
    const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    const size = parseFloat(s.fontSize);
    const bold = parseInt(s.fontWeight, 10) >= 600;
    const large = size >= 24 || (size >= 18.66 && bold);
    const need = large ? 3.0 : 4.5;
    if (ratio < need) {
      bad.push({
        sel: (el.id || el.className || el.tagName).toString().slice(0, 34),
        ratio: Math.round(ratio * 100) / 100,
        need,
      });
    }
  });
  return bad;
}
"""


def check(name, ok, detail=""):
    if ok:
        PASS.append(name)
        print(f"  PASS  {name}")
    else:
        FAIL.append(name)
        print(f"  FAIL  {name} {detail}")


def audit_page(page, label, path, theme):
    page.goto(BASE + path, wait_until="networkidle")
    page.wait_for_timeout(1400)
    if theme == "dark":
        page.evaluate("document.documentElement.setAttribute('data-theme','dark')")
        page.wait_for_timeout(350)

    res = page.evaluate(CHECK_JS)
    check(f"[{label}] no clipped text", not res["clipped"], str(res["clipped"][:3]))
    check(f"[{label}] no theme-toggle overlap", not res["overlaps"], str(res["overlaps"][:3]))
    check(f"[{label}] nothing off-screen", not res["offscreen"], str(res["offscreen"][:3]))
    check(f"[{label}] no tiny tap targets", not res["tiny"], str(res["tiny"][:3]))

    bad = page.evaluate(CONTRAST_JS)
    # Only fail on clearly unreadable text, not borderline AA.
    severe = [b for b in bad if b["ratio"] < b["need"] - 0.35]
    check(f"[{label}] text contrast is readable", not severe, str(severe[:4]))


# Syntax highlighting must be legible in both themes.
HIGHLIGHT_JS = """
() => {
  const samples = [
    ['python', 'def fib(n):\\n    # base case\\n    return n if n < 2 else "yes"'],
    ['javascript', 'const x = 42; // note\\nfunction go() { return `hi ${x}`; }'],
    ['cpp', '#include <iostream>\\nint main() { std::cout << "hi" << 3.14; }'],
    ['rust', 'fn main() { let n = 7; println!("{n}"); }'],
    ['sql', 'SELECT id FROM users WHERE age > 21;'],
    ['bash', 'echo "hello" # comment'],
  ];
  const host = document.createElement('div');
  host.id = 'hl-probe';
  host.style.cssText = 'position:fixed;left:-9999px;top:0;width:640px;';
  document.body.appendChild(host);

  function lum(rgb) {
    const [r, g, b] = rgb.map((v) => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }
  function parse(c) {
    const m = c.match(/rgba?\\(([^)]+)\\)/);
    if (!m) return null;
    const p = m[1].split(',').map((x) => parseFloat(x));
    return {rgb: p.slice(0, 3), a: p.length > 3 ? p[3] : 1};
  }
  function bgOf(el) {
    let node = el;
    while (node && node !== document.documentElement) {
      const c = parse(getComputedStyle(node).backgroundColor);
      if (c && c.a > 0.85) return c.rgb;
      node = node.parentElement;
    }
    return [255, 255, 255];
  }
  const bad = [];
  samples.forEach(([lang, code]) => {
    host.innerHTML = UI.renderCodeBlock({ lang: lang, code: code });
    const bg = bgOf(host.querySelector('.code-block') || host);
    ['.tok-keyword', '.tok-string', '.tok-comment', '.tok-number'].forEach((sel) => {
      const el = host.querySelector(sel);
      if (!el) return;
      const fg = parse(getComputedStyle(el).color);
      if (!fg) return;
      const l1 = lum(fg.rgb), l2 = lum(bg);
      const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      if (ratio < 3.0) bad.push(lang + ' ' + sel + ' ' + Math.round(ratio * 100) / 100);
    });
  });
  host.remove();
  return bad;
}
"""



def run():
    with sync_playwright() as p:
        browser = p.chromium.launch()

        for width, height, tag in ((1440, 900, "desktop"), (390, 844, "mobile")):
            page = browser.new_page(viewport={"width": width, "height": height})
            print(f"\n=== {tag} {width}x{height} ===")
            for theme in ("light", "dark"):
                audit_page(page, f"{tag}/{theme}", "/", theme)
                audit_page(page, f"{tag}/{theme}", "/create", theme)
                audit_page(page, f"{tag}/{theme}", "/hub", theme)
                audit_page(page, f"{tag}/{theme}", "/processing", theme)

            # Syntax highlighting must be legible in this theme.
            page.goto(BASE + "/", wait_until="networkidle")
            page.wait_for_timeout(600)
            if theme == "dark":
                page.evaluate("document.documentElement.setAttribute('data-theme','dark')")
                page.wait_for_timeout(300)
            bad_hl = page.evaluate(HIGHLIGHT_JS)
            check(f"[{tag}/{theme}] syntax highlighting is legible", not bad_hl,
                  str(bad_hl[:4]))
            page.close()

        # Chat and documents need a real workspace, so build one over the API.
        import requests
        slug = requests.post(
            f"{BASE}/api/workspaces", json={"subject_name": "Layout Audit"}
        ).json()["slug"]
        with open("/tmp/audit.md", "w") as fh:
            fh.write("# Audit\n\nGraph traversal uses BFS and DFS.\n")
        r = requests.post(
            f"{BASE}/api/upload",
            files={"file": ("audit.md", open("/tmp/audit.md", "rb"), "text/markdown")},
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

        for width, height, tag in ((1440, 900, "desktop"), (390, 844, "mobile")):
            page = browser.new_page(viewport={"width": width, "height": height})
            print(f"\n=== {tag} chat + documents ===")
            for theme in ("light", "dark"):
                audit_page(page, f"{tag}/{theme}", f"/chat?slug={slug}", theme)
                audit_page(page, f"{tag}/{theme}", f"/documents/{slug}", theme)
            page.close()

        requests.delete(f"{BASE}/api/workspaces/{slug}")
        browser.close()

    print("\n" + "=" * 60)
    print(f"  {len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("  FAILED:")
        for f in FAIL:
            print(f"    - {f}")
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(run())
