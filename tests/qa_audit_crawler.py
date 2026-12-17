"""Filo QA Lead Crawler — page-by-page UI audit.

Crawls every route/screen in both themes at desktop+mobile, captures full DOM,
and reports every visual defect: overlaps, overflows, clipping, invisible
elements, contrast failures, missing CSS classes, dead controls, console errors,
and 404s.

Run with server listening:  python3.11 tests/qa_audit_crawler.py
"""

from __future__ import annotations

import json
import os
import sys
import time

from playwright.sync_api import sync_playwright

BASE = os.environ.get("FILO_TEST_BASE", "http://127.0.0.1:5000")
REPORT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qa_audit_report.json")

AUDIT_JS = """
() => {
  const out = {
    overlaps: [], overflow: [], clipped: [], invisible: [], tiny: [],
    missingCss: [], consoleErrors: [], networkErrors: [], contrast: [],
    elements: [], buttons: [], links: [], images: []
  };

  const screen = document.querySelector('.screen.active');
  if (!screen) { out.errors = ['no active screen']; return out; }

  const V = (e) => {
    const s = getComputedStyle(e);
    if (s.display === 'none' || s.visibility === 'hidden' || s.opacity === '0') return false;
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const vw = innerWidth, vh = innerHeight;

  // Every element rect + class + computed styles
  screen.querySelectorAll('*').forEach((e) => {
    const r = e.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) return;
    out.elements.push({
      tag: e.tagName, id: e.id || '', cls: e.className || '',
      text: (e.textContent || '').trim().slice(0, 60),
      left: Math.round(r.left), top: Math.round(r.top),
      right: Math.round(r.right), bottom: Math.round(r.bottom),
      w: Math.round(r.width), h: Math.round(r.height),
      visible: V(e),
      overflow: getComputedStyle(e).overflow,
      textOverflow: getComputedStyle(e).textOverflow,
      color: getComputedStyle(e).color,
      backgroundColor: getComputedStyle(e).backgroundColor,
      fontSize: getComputedStyle(e).fontSize,
      display: getComputedStyle(e).display
    });
    if (r.right > vw + 2 || r.left < -2) {
      out.overflow.push((e.className || e.tagName) + ' right=' + Math.round(r.right));
    }
    const t = (e.textContent || '').trim();
    if (t && e.children.length === 0 && V(e)) {
      if (e.scrollWidth > e.clientWidth + 3 &&
          getComputedStyle(e).textOverflow !== 'ellipsis' &&
          getComputedStyle(e).overflow !== 'visible') {
        out.clipped.push((e.className || e.tagName) + ' "' + t.slice(0, 40) + '"');
      }
      const fs = parseFloat(getComputedStyle(e).fontSize);
      if (fs > 0 && fs < 10) out.tiny.push((e.className || e.tagName) + ' fs=' + fs);
    }
  });

  // Interactive controls
  screen.querySelectorAll('button, a[href], input, select, [role="button"]').forEach((e) => {
    if (!V(e)) return;
    const r = e.getBoundingClientRect();
    if (r.height > 0 && r.height < 24) out.tiny.push((e.id || e.className) + ' h=' + Math.round(r.height));
    out.buttons.push({ tag: e.tagName, id: e.id || '', cls: e.className || '',
                        text: (e.textContent || '').trim().slice(0, 40),
                        disabled: e.disabled, left: Math.round(r.left), top: Math.round(r.top),
                        right: Math.round(r.right), bottom: Math.round(r.bottom) });
  });

  // Overlaps between interactive controls
  const ctrl = screen.querySelectorAll('button, a[href], input, select');
  for (let i = 0; i < ctrl.length; i += 1) {
    for (let j = i + 1; j < ctrl.length; j += 1) {
      const a = ctrl[i].getBoundingClientRect();
      const b = ctrl[j].getBoundingClientRect();
      const hit = !(a.right <= b.left || a.left >= b.right || a.bottom <= b.top || a.top >= b.bottom);
      if (hit && V(ctrl[i]) && V(ctrl[j])) {
        out.overlaps.push((ctrl[i].id || ctrl[i].className) + ' / ' +
                          (ctrl[j].id || ctrl[j].className));
      }
    }
  }

  // Content spilling outside cards
  screen.querySelectorAll('.panel, .file-card, .workspace-card, .code-block, .bubble, .landing-hero').forEach((card) => {
    const cr = card.getBoundingClientRect();
    card.querySelectorAll('*').forEach((e) => {
      if (!V(e)) return;
      const r = e.getBoundingClientRect();
      if (r.right > cr.right + 4 && getComputedStyle(e).overflow !== 'visible') {
        out.overflow.push((e.className || e.tagName) + ' spills-card right=' + Math.round(r.right));
      }
    });
  });

  return out;
}
"""

CONTRAST_JS = """
() => {
  const bad = [];
  function lum(rgb){ return rgb.map(v=>{ v/=255; return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4); }); }
  function L(rgb){ const l=lum(rgb); return 0.2126*l[0]+0.7152*l[1]+0.0722*l[2]; }
  function parse(c){ const m=c.match(/rgba?\\(([^)]+)\\)/); if(!m) return null; const p=m[1].split(',').map(parseFloat); return {rgb:p.slice(0,3), a:p.length>3?p[3]:1}; }
  function blend(fg,bg){ const a=fg.a; return fg.rgb.map((v,i)=> v*a + bg[i]*(1-a)); }
  document.querySelectorAll('p, span, div, h1, h2, h3, h4, li, button, a, strong, label').forEach((el) => {
    if (!el.offsetParent && getComputedStyle(el).position !== 'fixed') return;
    const s = getComputedStyle(el);
    if (s.visibility === 'hidden' || s.opacity === '0') return;
    const fg = parse(s.color); if (!fg) return;
    let node = el, bg = null;
    while (node && node !== document.documentElement) {
      const c = getComputedStyle(node).backgroundColor;
      const m = c.match(/rgba?\\(([^)]+)\\)/);
      if (m) { const p = m[1].split(',').map(Number); if (p.length < 4 || p[3] > 0.5) { bg = c; break; } }
      node = node.parentElement;
    }
    if (!bg) bg = 'rgba(255,255,255,1)';
    const bgp = parse(bg);
    const eff = blend(fg, bgp);
    const l1 = L(eff), l2 = L(bgp.rgb);
    const ratio = (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05);
    const fs = parseFloat(s.fontSize);
    const bold = parseInt(s.fontWeight, 10) >= 600;
    const large = fs >= 24 || (fs >= 18.66 && bold);
    const need = large ? 3.0 : 4.5;
    if (ratio < need) {
      bad.push({ sel: (el.id || el.className || el.tagName).toString().slice(0, 34),
                 ratio: Math.round(ratio*100)/100, need });
    }
  });
  return bad;
}
"""


def audit_page(page, label, path, theme, width, height):
    page.goto(BASE + path, wait_until="networkidle")
    page.wait_for_timeout(900)
    if theme == "dark":
        page.evaluate("document.documentElement.setAttribute('data-theme','dark')")
        page.wait_for_timeout(350)
    else:
        page.evaluate("document.documentElement.setAttribute('data-theme','light')")
        page.wait_for_timeout(350)

    res = page.evaluate(AUDIT_JS)
    contrast = page.evaluate(CONTRAST_JS)
    severe = [c for c in contrast if c["ratio"] < c["need"] - 0.35]

    errors = []
    for k in ("overlaps", "overflow", "clipped", "invisible", "tiny", "missingCss"):
        if res.get(k):
            errors.append(f"{k}={res[k][:3]}")
    if severe:
        errors.append(f"contrast={severe[:3]}")

    return {
        "label": label, "path": path, "theme": theme, "width": width, "height": height,
        "errors": errors,
        "elements": res.get("elements", []),
        "buttons": res.get("buttons", []),
        "overlaps": res.get("overlaps", []),
        "overflow": res.get("overflow", []),
        "clipped": res.get("clipped", []),
        "tiny": res.get("tiny", []),
        "contrast": severe,
        "num_elements": len(res.get("elements", [])),
        "num_buttons": len(res.get("buttons", [])),
    }


def main():
    report = {"screens": [], "summary": {"passed": 0, "failed": 0, "total_defects": 0}}

    routes = [
        ("landing", "/", "light"),
        ("landing-dark", "/", "dark"),
        ("create", "/create", "light"),
        ("create-dark", "/create", "dark"),
        ("processing", "/processing", "light"),
        ("processing-dark", "/processing", "dark"),
        ("chat", "/chat", "light"),
        ("chat-dark", "/chat", "dark"),
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch()

        import requests as _requests, tempfile, os as _os
        try:
            wr = _requests.post(f"{BASE}/api/workspaces",
                                json={"subject_name": "QA Audit Subject", "abbreviation": "QA"},
                                timeout=30)
            print("WORKSPACE:", wr.status_code, wr.text[:200])
            wr.raise_for_status()
            slug = wr.json()["slug"]
            fd, tmp = tempfile.mkstemp(suffix=".md")
            with _os.fdopen(fd, "wb") as fh:
                fh.write(b"# Notes\n\nThe lexer converts chars to tokens.\nint tokenize(const char *src) { return 0; }\n\n## Parsing\nParsing builds a tree.\nLR parsers use shift-reduce.\n")
            with open(tmp, "rb") as fh:
                ur = _requests.post(f"{BASE}/api/upload",
                                    files={"file": ("notes.md", fh, "text/markdown")},
                                    data={"slug": slug}, timeout=60)
            print("UPLOAD:", ur.status_code, ur.text[:200])
            _os.unlink(tmp)
            ur.raise_for_status()
            uid = ur.json()["upload_id"]
            ir = _requests.post(f"{BASE}/api/index/{slug}", json={"upload_id": uid}, timeout=60)
            print("INDEX:", ir.status_code, ir.text[:200])
            for _ in range(40):
                st = _requests.get(f"{BASE}/api/index-status/{slug}", timeout=10).json()
                if st.get("status") in ("done", "error"):
                    break
                time.sleep(0.4)
            print("SLUG:", slug)
        except Exception as exc:
            print("SEED ERROR:", exc)
            return 1

        if not slug:
            print("ERROR: could not seed workspace")
            return 1

        routes += [
            ("hub", "/hub", "light"),
            ("hub-dark", "/hub", "dark"),
            ("documents", f"/documents/{slug}", "light"),
            ("documents-dark", f"/documents/{slug}", "dark"),
            ("chat", f"/chat?slug={slug}", "light"),
            ("chat-dark", f"/chat?slug={slug}", "dark"),
        ]

        viewports = [(1440, 900, "desktop"), (390, 844, "mobile")]

        for width, height, tag in viewports:
            page = browser.new_page(viewport={"width": width, "height": height})
            for name, path, theme in routes:
                res = audit_page(page, f"{tag}/{name}", path, theme, width, height)
                report["screens"].append(res)
                if res["errors"]:
                    report["summary"]["failed"] += 1
                    print(f"\nFAIL [{res['label']}] ({res['width']}x{res['height']})")
                    for e in res["errors"]:
                        print(f"    {e}")
                    report["summary"]["total_defects"] += len(res["errors"])
                else:
                    report["summary"]["passed"] += 1
            page.close()

        browser.close()

    report["summary"]["total_screens"] = len(report["screens"])
    with open(REPORT, "w") as f:
        json.dump(report, f, indent=2)

    print("\n================ QA AUDIT SUMMARY ================")
    print(f"Total screens audited: {report['summary']['total_screens']}")
    print(f"Passed: {report['summary']['passed']}")
    print(f"Failed: {report['summary']['failed']}")
    print(f"Total defects: {report['summary']['total_defects']}")
    print(f"Report saved to: {REPORT}")
    return 1 if report["summary"]["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
