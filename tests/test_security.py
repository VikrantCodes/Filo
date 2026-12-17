"""Security and contract regression tests for Filo.

Run with:  python3.11 tests/test_security.py
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests  # noqa: E402

BASE = os.environ.get("FILO_TEST_BASE", "http://127.0.0.1:5000")
PASS, FAIL = [], []


def check(name, condition, detail=""):
    if condition:
        PASS.append(name)
        print(f"  PASS  {name}")
    else:
        FAIL.append(name)
        print(f"  FAIL  {name} {detail}")


def multipart(name, content, filename="notes.txt", ctype="text/plain"):
    return {"file": (filename, io.BytesIO(content), ctype)}


print("\n=== 1. Path traversal / arbitrary file read + delete ===")
# A client-supplied path must not be honoured.
secret = tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False)
secret.write("TOP SECRET CONTENT 12345")
secret.close()
r = requests.post(f"{BASE}/api/workspaces", json={"subject_name": "Sec Test"})
slug = r.json()["slug"]
r = requests.post(
    f"{BASE}/api/index/{slug}",
    json={"saved_path": secret.name, "filename": "notes.txt"},
)
check("index rejects client-supplied path", r.status_code == 400, f"got {r.status_code}")
check("secret file not deleted", os.path.exists(secret.name))

# Slug traversal must be refused.
for bad in ["..", ".", "../../etc"]:
    r = requests.delete(f"{BASE}/api/workspaces/{bad}")
    check(f"delete rejects slug {bad!r}", r.status_code == 404, f"got {r.status_code}")
r = requests.get(f"{BASE}/api/workspaces/{'..'}")
check("get rejects traversal slug", r.status_code == 404, f"got {r.status_code}")
check("workspaces root still intact", os.path.isdir("workspaces"))

print("\n=== 2. Upload id contract (no paths leak) ===")
r = requests.post(f"{BASE}/api/upload", files=multipart("n", b"hello world"),
                  data={"subject_name": "Upload Contract"})
body = r.json()
check("upload returns upload_id", "upload_id" in body, str(body))
check("upload does NOT return saved_path", "saved_path" not in body, str(body))
upload_id = body.get("upload_id")
check("upload id is opaque hex", upload_id and len(upload_id) == 32 and all(
    c in "0123456789abcdef" for c in upload_id), str(upload_id))
# The server decides the slug; index against the one it returned.
upload_slug = body["slug"]

r = requests.post(f"{BASE}/api/index/{upload_slug}", json={"upload_id": "deadbeef"})
check("index rejects unknown upload id", r.status_code == 400, f"got {r.status_code}")

r = requests.post(f"{BASE}/api/index/{upload_slug}", json={"upload_id": upload_id})
check("index accepts valid upload id", r.status_code == 200, f"got {r.status_code}")

# The same upload id must not start a second indexing job.
r = requests.post(f"{BASE}/api/index/{upload_slug}", json={"upload_id": upload_id})
check("index rejects a duplicate claim", r.status_code == 409, f"got {r.status_code}")

print("\n=== 3. JSON body validation ===")
r = requests.post(f"{BASE}/api/chat", data="[1,2,3]",
                  headers={"Content-Type": "application/json"})
check("chat rejects list body", r.status_code == 400, f"got {r.status_code}")
r = requests.post(f"{BASE}/api/chat", json={"slug": 123, "message": "hi"})
check("chat rejects non-string slug", r.status_code == 400, f"got {r.status_code}")
r = requests.post(f"{BASE}/api/workspaces", json={"subject_name": 42})
check("workspaces rejects non-string name", r.status_code == 400, f"got {r.status_code}")

print("\n=== 4. Unknown workspace ===")
r = requests.post(f"{BASE}/api/chat", json={"slug": "no-such-workspace-xyz",
                                            "message": "hello"})
check("chat 404s unknown workspace", r.status_code == 404, f"got {r.status_code}")
r = requests.get(f"{BASE}/api/workspaces/no-such-workspace-xyz/documents")
check("documents 404s unknown workspace", r.status_code == 404, f"got {r.status_code}")

print("\n=== 5. Size limits ===")
r = requests.get(f"{BASE}/api/supported-types")
check("supported-types advertises a max size", "max_upload_mb" in r.json())
r = requests.post(f"{BASE}/api/upload", files=multipart("n", b""),
                  data={"subject_name": "Empty File"})
check("empty upload rejected", r.status_code == 400, f"got {r.status_code}")

print("\n=== 6. Ollama status is distinct from app health ===")
r = requests.get(f"{BASE}/api/ollama-status")
check("ollama-status endpoint exists", r.status_code == 200)
check("ollama-status reports ok flag", "ok" in r.json())

print("\n=== 7. CORS is not wide open ===")
r = requests.get(f"{BASE}/api/workspaces",
                 headers={"Origin": "https://evil.example.com"})
allow = r.headers.get("Access-Control-Allow-Origin", "")
check("no ACAO for foreign origin", not allow, f"got {allow!r}")
r = requests.get(f"{BASE}/api/workspaces",
                 headers={"Origin": "http://127.0.0.1:5000"})
allow = r.headers.get("Access-Control-Allow-Origin", "")
check("ACAO present for local origin", bool(allow), f"got {allow!r}")

print("\n=== 8. Cleanup ===")
requests.delete(f"{BASE}/api/workspaces/{slug}")
requests.delete(f"{BASE}/api/workspaces/{upload_slug}")
os.unlink(secret.name)

leftovers = [f for f in os.listdir("uploads")] if os.path.isdir("uploads") else []
check("no upload leftovers", not leftovers, str(leftovers))

print(f"\n{'=' * 58}\n  {len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    print("  FAILED:")
    for f in FAIL:
        print(f"    - {f}")
print("=" * 58)
sys.exit(1 if FAIL else 0)
