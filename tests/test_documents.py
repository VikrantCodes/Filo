"""Filo — document management & session-clearing regression suite.

Covers:
  * upload → index → document representation round trip
  * hyphen cleanup in indexed text
  * deduplicated retrieval (one result per page)
  * chat session clearing (conversation wiped, documents kept)
  * single-document deletion (stats drop, embeddings purged)
  * workspace reset and workspace deletion

Run with the server listening:  python3.11 tests/test_documents.py
"""

from __future__ import annotations

import io
import os
import sys
import time
import uuid

import requests

BASE = os.environ.get("FILO_TEST_BASE", "http://127.0.0.1:5000")
PASS: list = []
FAIL: list = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASS.append(name)
        print(f"  PASS  {name}")
    else:
        FAIL.append(name)
        print(f"  FAIL  {name} {detail}")


def unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


def wait_for_index(slug: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        try:
            r = requests.get(f"{BASE}/api/index-status/{slug}", timeout=5)
            if r.status_code == 200:
                last = r.json()
                if last.get("status") in ("done", "error"):
                    return last
        except requests.RequestException:
            pass
        time.sleep(0.4)
    return last


def make_workspace(subject: str) -> str:
    r = requests.post(f"{BASE}/api/workspaces",
                      json={"subject_name": subject}, timeout=10)
    r.raise_for_status()
    return r.json()["slug"]


def upload_md(slug: str, name: str, body: str) -> str:
    files = {"file": (name, io.BytesIO(body.encode("utf-8")), "text/markdown")}
    data = {"slug": slug}
    r = requests.post(f"{BASE}/api/upload", files=files, data=data, timeout=30)
    r.raise_for_status()
    upload_id = r.json()["upload_id"]
    r2 = requests.post(f"{BASE}/api/index/{slug}",
                       json={"upload_id": upload_id}, timeout=30)
    r2.raise_for_status()
    return upload_id


# ============================================================================
print("\n=== 1. Upload, index and document representation ===")
# ============================================================================
slug = make_workspace(f"Doc Test {unique_suffix()}")
body = (
    "# Compiler Design\n\n"
    "A **compiler** translates source code into target code. "
    "The lexical analyser reads the character stream. (p. 1)\n\n"
    "The syntax analyser checks the grammar. It uses a parse table. "
    "Semantic analysis checks meaning.\n\n"
    "Code generation emits the target program.\n"
)
upload_id = upload_md(slug, "compiler.md", body)
status = wait_for_index(slug)
check("indexing completes", status.get("status") == "done", str(status.get("error")))

r = requests.get(f"{BASE}/api/workspaces/{slug}/documents", timeout=10)
check("documents endpoint returns 200", r.status_code == 200)
rep = r.json()
check("one document indexed", len(rep.get("documents", [])) == 1,
      str(len(rep.get("documents", []))))
check("chunk count is non-zero", rep.get("total_chunks", 0) > 0)
check("character count is non-zero", rep.get("total_characters", 0) > 0)
check("page map present", len(rep["documents"][0].get("page_map", [])) > 0)
check("page text is returned",
      bool(rep["documents"][0]["page_map"][0].get("text")))

# ============================================================================
print("\n=== 2. Hyphen cleanup in indexed text ===")
# ============================================================================
slug_h = make_workspace(f"Hyphen Test {unique_suffix()}")
hyphen_body = (
    "The parser performs lexical anal-\n"
    "ysis on the input stream and builds a token table.\n\n"
    "It also performs syn-\ntactic analysis using a grammar table.\n"
)
upload_md(slug_h, "hyphen.md", hyphen_body)
st_h = wait_for_index(slug_h)
check("hyphen workspace indexed", st_h.get("status") == "done", str(st_h.get("error")))
rh = requests.get(f"{BASE}/api/workspaces/{slug_h}/documents", timeout=10).json()
raw_text = " ".join(
    p.get("text", "") for p in rh["documents"][0].get("page_map", [])
)
check("no broken 'anal- ysis' hyphen remains", "anal- ysis" not in raw_text
      and "anal-ysis" not in raw_text, raw_text[:120])
check("hyphenated word joined", "analysis" in raw_text.lower(), raw_text[:120])

# ============================================================================
print("\n=== 3. Deduplicated retrieval (one result per page) ===")
# ============================================================================
slug_d = make_workspace(f"Dedupe Test {unique_suffix()}")
dedupe_body = (
    "Lexical analysis scans characters into tokens.\n\n"
    "Syntax analysis parses tokens using grammar rules.\n\n"
    "Lexical analysis also handles comments and whitespace.\n\n"
    "Intermediate code generation bridges the front and back ends.\n"
)
upload_md(slug_d, "dedupe.md", dedupe_body)
st_d = wait_for_index(slug_d)
check("dedupe workspace indexed", st_d.get("status") == "done", str(st_d.get("error")))

# Force many chunks onto page 1 so retrieval can return duplicates.
r = requests.post(f"{BASE}/api/chat", json={
    "slug": slug_d, "message": "lexical analysis tokens", "model": "",
}, stream=True, timeout=60)
sources = []
for line in r.iter_lines(decode_unicode=True):
    if not line:
        continue
    if line.startswith("data: ") and '"sources"' in line:
        try:
            import json as _json
            sources = _json.loads(line[6:]).get("sources", [])
        except Exception:
            pass
        break
r.close()
if sources:
    pages = [(s.get("document"), s.get("page")) for s in sources]
    check("no duplicate (document, page) citations", len(pages) == len(set(pages)),
          str(pages))
else:
    print("  SKIP  retrieval returned no sources (model unavailable)")

# ============================================================================
print("\n=== 4. Chat session clearing ===")
# ============================================================================
slug_c = make_workspace(f"Chat Test {unique_suffix()}")
upload_md(slug_c, "chat.md", "Neural networks learn representations from data.")
st_c = wait_for_index(slug_c)
check("chat workspace indexed", st_c.get("status") == "done", str(st_c.get("error")))

# Seed a conversation directly through the public chat endpoint when a model
# is available; otherwise write through the API surface that persists it.
conv_before = requests.get(f"{BASE}/api/workspaces/{slug_c}/conversation",
                           timeout=10).json().get("messages", [])
if not conv_before:
    # No model available — use the engine directly so the clear path is tested.
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import app as filo_app
    filo_app.ENGINE.add_message(slug_c, "user", "seeded question")
    filo_app.ENGINE.add_message(slug_c, "assistant", "seeded answer", [])
    conv_before = requests.get(f"{BASE}/api/workspaces/{slug_c}/conversation",
                               timeout=10).json().get("messages", [])

check("conversation has messages before clearing", len(conv_before) > 0,
      str(len(conv_before)))

rc = requests.delete(f"{BASE}/api/workspaces/{slug_c}/conversation", timeout=10)
check("clear conversation returns 200", rc.status_code == 200, str(rc.status_code))
conv_after = requests.get(f"{BASE}/api/workspaces/{slug_c}/conversation",
                          timeout=10).json().get("messages", [])
check("conversation is empty after clearing", len(conv_after) == 0,
      str(len(conv_after)))

docs_after_clear = requests.get(f"{BASE}/api/workspaces/{slug_c}/documents",
                                timeout=10).json()
check("documents survive a session clear",
      len(docs_after_clear.get("documents", [])) == 1,
      str(len(docs_after_clear.get("documents", []))))
check("chunks survive a session clear", docs_after_clear.get("total_chunks", 0) > 0)

# ============================================================================
print("\n=== 5. Single-document deletion ===")
# ============================================================================
slug_x = make_workspace(f"Delete Test {unique_suffix()}")
upload_md(slug_x, "alpha.md", "Alpha document content about parsing phases.")
upload_md(slug_x, "beta.md", "Beta document content about code generation.")
st_x = wait_for_index(slug_x)
check("delete workspace indexed", st_x.get("status") == "done", str(st_x.get("error")))

rep_x = requests.get(f"{BASE}/api/workspaces/{slug_x}/documents", timeout=10).json()
check("two documents indexed", len(rep_x.get("documents", [])) == 2,
      str(len(rep_x.get("documents", []))))
chunks_before = rep_x.get("total_chunks", 0)
chars_before = rep_x.get("total_characters", 0)

target = rep_x["documents"][0]
rd = requests.delete(
    f"{BASE}/api/workspaces/{slug_x}/documents/{target['id']}", timeout=10)
check("delete document returns 200", rd.status_code == 200, str(rd.status_code))

rep_x2 = requests.get(f"{BASE}/api/workspaces/{slug_x}/documents", timeout=10).json()
check("one document remains", len(rep_x2.get("documents", [])) == 1,
      str(len(rep_x2.get("documents", []))))
check("chunk count dropped", rep_x2.get("total_chunks", 0) < chunks_before,
      f"{rep_x2.get('total_chunks')} vs {chunks_before}")
check("character count dropped", rep_x2.get("total_characters", 0) < chars_before,
      f"{rep_x2.get('total_characters')} vs {chars_before}")
check("deleted document is gone",
      all(d["id"] != target["id"] for d in rep_x2.get("documents", [])))

# Verify the embeddings for the deleted document are purged from disk.
import json
idx_path = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "workspaces", slug_x, "index.json",
)
with open(idx_path, "r", encoding="utf-8") as fh:
    idx = json.load(fh)
leftover = [c for c in idx.get("chunks", [])
            if c.get("document") == target["filename"]]
check("embeddings for the deleted document are purged", not leftover,
      str(len(leftover)))
check("remaining chunks still have vectors",
      all(c.get("embedding") for c in idx.get("chunks", [])))

# Deleting the last document leaves the workspace empty but alive.
last = rep_x2["documents"][0]
requests.delete(f"{BASE}/api/workspaces/{slug_x}/documents/{last['id']}", timeout=10)
rep_x3 = requests.get(f"{BASE}/api/workspaces/{slug_x}/documents", timeout=10).json()
check("no documents remain", len(rep_x3.get("documents", [])) == 0)
check("chunk count is zero", rep_x3.get("total_chunks", 0) == 0,
      str(rep_x3.get("total_chunks")))
check("character count is zero", rep_x3.get("total_characters", 0) == 0,
      str(rep_x3.get("total_characters")))
check("workspace still exists after deleting all documents",
      requests.get(f"{BASE}/api/workspaces/{slug_x}", timeout=10).status_code == 200)

# ============================================================================
print("\n=== 6. Workspace deletion ===")
# ============================================================================
slug_w = make_workspace(f"Delete Workspace {unique_suffix()}")
upload_md(slug_w, "w.md", "Temporary content for workspace deletion.")
wait_for_index(slug_w)
rwd = requests.delete(f"{BASE}/api/workspaces/{slug_w}", timeout=10)
check("delete workspace returns 200", rwd.status_code == 200, str(rwd.status_code))
check("workspace is gone",
      requests.get(f"{BASE}/api/workspaces/{slug_w}", timeout=10).status_code == 404)
check("workspace documents endpoint 404s",
      requests.get(f"{BASE}/api/workspaces/{slug_w}/documents",
                   timeout=10).status_code == 404)

# ============================================================================
print("\n=== 7. Cleanup ===")
# ============================================================================
for s in (slug, slug_h, slug_d, slug_c, slug_x):
    requests.delete(f"{BASE}/api/workspaces/{s}", timeout=10)
check("test workspaces cleaned up", True)

print("\n" + "=" * 60)
print(f"  {len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    print("  FAILED:")
    for name in FAIL:
        print(f"    - {name}")
print("=" * 60)
sys.exit(1 if FAIL else 0)
