"""Filo — Offline Document RAG Study Assistant.

Flask backend serving a single-page Vanilla JS frontend and powering:
  * workspace creation & document upload
  * background indexing with step-by-step status
  * streaming RAG chat via Ollama (localhost:11434)
  * persistent per-workspace chat history

The frontend is a single-page Vanilla JS app. Every wireframe also has a real
server route so deep links (e.g. /workspace/compiler-design) resolve correctly
and the browser back/forward buttons behave correctly.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
import glob
from typing import Dict, List, Optional, Set

from flask import Flask, jsonify, request, Response, render_template
from flask_cors import CORS

from document_parser import (
    ALL_EXT, BASENAME_EXT, accept_attribute, extension_of,
    file_kind, kind_label, parse_file,
)
from rag_engine import RagEngine

# --------------------------------------------------------------------------- config
OLLAMA_BASE = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")

UPLOAD_ROOT = os.path.realpath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
)
os.makedirs(UPLOAD_ROOT, exist_ok=True)

MAX_UPLOAD_BYTES = int(os.environ.get("FILLO_MAX_UPLOAD_MB", "50")) * 1024 * 1024
MAX_CONTENT_LENGTH = MAX_UPLOAD_BYTES + 1024 * 1024

# Same-origin SPA: mutating requests also check the Origin header.
LOCAL_ORIGINS = {
    "http://127.0.0.1:5000", "http://localhost:5000",
    "http://127.0.0.1:5050", "http://localhost:5050",
    "http://127.0.0.1:8080", "http://localhost:8080",
}
if OLLAMA_BASE not in ("http://localhost:11434", "http://127.0.0.1:11434"):
    LOCAL_ORIGINS.add(OLLAMA_BASE)

app = Flask(__name__, static_folder="static", template_folder="templates")
CORS(
    app,
    resources={r"/api/*": {"origins": sorted(LOCAL_ORIGINS)}},
    methods=["GET", "POST", "DELETE", "PATCH"],
)

# Cache-busting version for static assets. Bump this whenever CSS/JS change so
# browsers fetch the new files instead of serving a stale (broken-looking) UI.
ASSET_VERSION = "14"


@app.context_processor
def inject_asset_version():
    return {"asset_version": ASSET_VERSION}


ENGINE = RagEngine()

# Server-side registry of uploaded files. Client sees only an opaque upload id.
UPLOADS: Dict[str, dict] = {}
UPLOAD_LOCK = threading.Lock()
UPLOAD_TTL_SECONDS = int(os.environ.get("FILLO_UPLOAD_TTL", "3600"))

# Upload ids that have completed indexing — used to reject duplicate claims.
INDEXED_UPLOADS: Set[str] = set()
INDEXED_LOCK = threading.Lock()

# In-memory indexing status: slug -> {step, status, progress, error, result}
INDEX_STATUS: Dict[str, dict] = {}
INDEX_LOCK = threading.Lock()

# Workspace generation counter — invalidates in-flight jobs on delete.
WORKSPACE_GENERATION: Dict[str, int] = {}
GENERATION_LOCK = threading.Lock()

SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _generation(slug: str) -> int:
    with GENERATION_LOCK:
        return WORKSPACE_GENERATION.get(slug, 0)


def _bump_generation(slug: str) -> None:
    with GENERATION_LOCK:
        WORKSPACE_GENERATION[slug] = WORKSPACE_GENERATION.get(slug, 0) + 1


def _sweep_orphan_upload_files() -> None:
    import glob
    for f in glob.glob(os.path.join(UPLOAD_ROOT, "*")):
        basename = os.path.basename(f)
        if "_" not in basename:
            continue
        uid = basename.split("_")[0]
        if len(uid) != 32 or not all(c in "0123456789abcdef" for c in uid):
            continue
        with UPLOAD_LOCK:
            if uid not in UPLOADS:
                try:
                    os.remove(f)
                except OSError:
                    pass


# ============================================================================
# pages
# ============================================================================

def _set_status(slug: str, *, step: Optional[str] = None,
                status: Optional[str] = None, progress: Optional[int] = None,
                error: Optional[str] = None,
                result: Optional[dict] = None,
                job_id: Optional[str] = None,
                files_total: Optional[int] = None,
                files_done: Optional[int] = None,
                current_file: Optional[str] = None) -> None:
    with INDEX_LOCK:
        st = INDEX_STATUS.setdefault(slug, {
            "step": "extracting", "status": "running", "progress": 0,
            "error": None, "result": None,
            "updated_at": time.time(),
        })
        st["updated_at"] = time.time()
        if job_id is not None:
            st["job_id"] = job_id
        if files_total is not None:
            st["files_total"] = files_total
        if files_done is not None:
            st["files_done"] = files_done
        if current_file is not None:
            st["current_file"] = current_file
        if status is not None and status != st.get("status"):
            if status == "running":
                st["error"] = None
                st["result"] = None
                st.pop("finished_at", None)
        if step is not None:
            st["step"] = step
        if status is not None:
            st["status"] = status
        if progress is not None:
            st["progress"] = progress
        if error is not None:
            st["error"] = error
        if result is not None:
            st["result"] = result
        if status in ("done", "error"):
            st["finished_at"] = time.time()


@app.get("/api/index-status")
def index_status_recent():
    """Return the most recent indexing job across all workspaces.

    Used to recover state when /processing is loaded without an in-memory
    upload (e.g. a hard reload), so the client can resume polling or show
    the finished state instead of spinning forever.
    """
    with INDEX_LOCK:
        if not INDEX_STATUS:
            return jsonify({"error": "no indexing jobs"}), 404
        slug = max(INDEX_STATUS, key=lambda s: INDEX_STATUS[s].get("updated_at", 0))
        st = dict(INDEX_STATUS[slug])
    st["slug"] = slug
    return jsonify(st)


def _get_status(slug: str) -> dict:
    with INDEX_LOCK:
        return dict(INDEX_STATUS.get(slug, {
            "step": "extracting", "status": "idle", "progress": 0,
            "error": None, "result": None,
        }))


def _json_body() -> dict:
    data = request.get_json(silent=True)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("request body must be a JSON object")
    return data


def _string(data: dict, key: str, default: str = "") -> str:
    value = data.get(key, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValueError(f"'{key}' must be a string")
    return value.strip()


def _reject_cross_origin() -> Optional[tuple]:
    origin = request.headers.get("Origin")
    if not origin:
        return None
    if origin in LOCAL_ORIGINS:
        return None
    return (jsonify({"error": "cross-origin requests are not allowed"}), 403)


def _safe_filename(filename: str) -> str:
    base = os.path.basename(filename or "document")
    base = SAFE_NAME_RE.sub("_", base).strip("._") or "document"
    stem, ext = os.path.splitext(base)
    stem = stem[:60] or "document"
    ext = ext[:12]
    return f"{stem}{ext}"


def _sweep_stale_uploads() -> None:
    cutoff = time.time() - UPLOAD_TTL_SECONDS
    stale: List[tuple] = []
    with UPLOAD_LOCK:
        for uid, meta in UPLOADS.items():
            if meta.get("state") == "indexing":
                continue
            if meta.get("created_at", 0) < cutoff:
                stale.append((uid, meta.get("path")))
        for uid, _ in stale:
            UPLOADS.pop(uid, None)
    for _uid, path in stale:
        if path:
            try:
                os.remove(path)
            except OSError:
                pass


# ============================================================================
# pages
# ============================================================================

@app.get("/")
@app.get("/landing")
def page_landing():
    return render_template("index.html")


@app.get("/create")
@app.get("/new")
def page_create():
    return render_template("index.html")


@app.get("/processing")
def page_processing():
    return render_template("index.html")


@app.get("/hub")
@app.get("/workspaces")
def page_hub():
    return render_template("index.html")


@app.get("/chat")
@app.get("/workspace/<slug>")
def page_chat(slug: Optional[str] = None):
    return render_template("index.html")


@app.get("/documents/<slug>")
def page_documents(slug: str):
    return render_template("index.html")


@app.get("/doc-viewer/<slug>/<doc_id>")
def page_doc_viewer(slug: str, doc_id: str):
    return render_template("index.html")


# ============================================================================
# API
# ============================================================================

@app.get("/api/health")
def health():
    return jsonify({"ok": True})


@app.get("/api/ollama-status")
def ollama_status():
    try:
        import requests
        resp = requests.get(f"{OLLAMA_BASE}/api/tags", timeout=3)
        resp.raise_for_status()
        models = [m.get("name") for m in resp.json().get("models", [])
                  if m.get("name")]
        return jsonify({"ok": True, "models": models})
    except Exception:  # noqa: BLE001
        return jsonify({"ok": False, "models": []})


@app.get("/api/workspaces")
def list_workspaces():
    return jsonify({"workspaces": ENGINE.list_workspaces()})


@app.get("/api/workspaces/<slug>")
def get_workspace(slug: str):
    meta = ENGINE.get_workspace(slug)
    if not meta:
        return jsonify({"error": "workspace not found"}), 404
    return jsonify(meta)


@app.delete("/api/workspaces/<slug>")
def delete_workspace(slug: str):
    blocked = _reject_cross_origin()
    if blocked:
        return blocked
    if not ENGINE.delete_workspace(slug):
        return jsonify({"error": "workspace not found"}), 404
    _bump_generation(slug)
    with INDEX_LOCK:
        INDEX_STATUS.pop(slug, None)
    with UPLOAD_LOCK:
        orphan_paths = [
            m["path"] for m in UPLOADS.values() if m.get("slug") == slug
        ]
        for uid, m in list(UPLOADS.items()):
            if m.get("slug") == slug:
                UPLOADS.pop(uid, None)
    for path in orphan_paths:
        try:
            os.remove(path)
        except OSError:
            pass
    return jsonify({"deleted": slug})


@app.post("/api/workspaces")
def create_workspace():
    blocked = _reject_cross_origin()
    if blocked:
        return blocked
    try:
        data = _json_body()
        subject_name = _string(data, "subject_name")
        abbreviation = _string(data, "abbreviation") or None
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not subject_name:
        return jsonify({"error": "subject_name is required"}), 400
    try:
        slug = ENGINE.create_workspace(subject_name, abbreviation)
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": str(exc)}), 500
    return jsonify({"slug": slug, "subject_name": subject_name,
                    "abbreviation": abbreviation or ""}), 201


@app.get("/api/supported-types")
def supported_types():
    return jsonify({
        "accept": accept_attribute(),
        "extensions": sorted(ALL_EXT),
        "basenames": sorted(BASENAME_EXT.keys()),
        "labels": {ext: kind_label("x" + ext) for ext in sorted(ALL_EXT)},
        "max_upload_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
    })


@app.post("/api/upload")
def upload():
    blocked = _reject_cross_origin()
    if blocked:
        return blocked

    # Support both single file (legacy) and multiple files
    files = request.files.getlist("file")
    if not files or all(not f or not f.filename for f in files):
        return jsonify({"error": "no file provided"}), 400

    slug = (request.form.get("slug") or "").strip()
    subject_name = (request.form.get("subject_name") or "").strip()
    abbreviation = (request.form.get("abbreviation") or "").strip() or None

    if slug:
        if not ENGINE.get_workspace(slug):
            return jsonify({"error": "workspace not found"}), 404
    else:
        if not subject_name:
            return jsonify({"error": "workspace name is required"}), 400
        slug = ENGINE.find_workspace_by_name(subject_name) or \
            ENGINE.create_workspace(subject_name, abbreviation)

    results = []
    errors = []

    for file in files:
        if not file or not file.filename:
            continue

        original_name = os.path.basename(file.filename)
        ext = extension_of(original_name)
        if ext not in ALL_EXT:
            errors.append({
                "filename": original_name,
                "error": f"unsupported file type '{ext or original_name}'. "
                         f"Supported: {', '.join(sorted(ALL_EXT))}"
            })
            continue

        upload_id = uuid.uuid4().hex
        safe_name = _safe_filename(original_name)
        saved_path = os.path.join(UPLOAD_ROOT, f"{upload_id}_{safe_name}")

        try:
            file.save(saved_path)
            size = os.path.getsize(saved_path)
            if size > MAX_UPLOAD_BYTES:
                raise ValueError("file is too large")
            if size == 0:
                raise ValueError("the uploaded file is empty")
        except (OSError, ValueError) as exc:
            try:
                os.remove(saved_path)
            except OSError:
                pass
            if isinstance(exc, ValueError):
                errors.append({
                    "filename": original_name,
                    "error": str(exc)
                })
            else:
                app.logger.warning("upload save failed: %s", exc)
                errors.append({
                    "filename": original_name,
                    "error": "the file could not be saved"
                })
            continue

        with UPLOAD_LOCK:
            UPLOADS[upload_id] = {
                "slug": slug,
                "filename": original_name,
                "path": saved_path,
                "size": size,
                "created_at": time.time(),
            }

        results.append({
            "upload_id": upload_id,
            "slug": slug,
            "filename": original_name,
            "kind": file_kind(original_name),
            "kind_label": kind_label(original_name),
            "size": size,
            "status": "uploaded",
        })

    _sweep_stale_uploads()
    _set_status(slug, step="extracting", status="running", progress=10)

    # If all uploads failed, return 400
    if len(results) == 0 and errors:
        return jsonify({"error": errors[0]["error"], "errors": errors}), 400

    # Legacy single-file response format
    if len(results) == 1 and not errors:
        return jsonify(results[0]), 201

    # Multi-file response format
    return jsonify({
        "uploads": results,
        "errors": errors,
        "count": len(results),
        "total": len(files),
    }), 201


@app.post("/api/index/<slug>")
def start_indexing(slug: str):
    """Index one or many uploaded files into a workspace.

    Accepts either ``{"upload_id": "..."}`` or ``{"upload_ids": [...]}``.
    A batch is processed sequentially inside a single job so the UI gets one
    coherent progress report instead of a race between several jobs.
    """
    blocked = _reject_cross_origin()
    if blocked:
        return blocked

    try:
        data = _json_body()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    # Collect the requested uploads, de-duplicated but order-preserving.
    upload_ids: List[str] = []
    raw_ids = data.get("upload_ids")
    if isinstance(raw_ids, list):
        upload_ids.extend(str(u).strip() for u in raw_ids if str(u).strip())
    single = data.get("upload_id")
    if isinstance(single, str) and single.strip():
        upload_ids.append(single.strip())
    upload_ids = list(dict.fromkeys(upload_ids))

    if not upload_ids:
        return jsonify({"error": "upload_id is required"}), 400

    with INDEXED_LOCK:
        already = [u for u in upload_ids if u in INDEXED_UPLOADS]
    if already:
        return jsonify({"error": "this upload is already being indexed"}), 409

    # Claim every upload up-front so a batch cannot be half-indexed.
    jobs: List[tuple] = []
    with UPLOAD_LOCK:
        for uid in upload_ids:
            entry = UPLOADS.get(uid)
            if not entry:
                return jsonify({"error": "unknown upload — upload the files again"}), 400
            if entry.get("state") == "indexing":
                return jsonify({"error": "this upload is already being indexed"}), 409
            if entry["slug"] != slug:
                return jsonify({"error": "upload does not belong to this workspace"}), 400
            entry["state"] = "indexing"
            entry["claimed_at"] = time.time()
            jobs.append((uid, entry["path"], entry["filename"]))

    # The files must still exist before the worker starts.
    for uid, path_on_disk, _name in jobs:
        if not os.path.isfile(path_on_disk):
            with UPLOAD_LOCK:
                UPLOADS.pop(uid, None)
            return jsonify({"error": "one of the uploaded files is no longer available"}), 400

    generation = _generation(slug)
    job_id = uuid.uuid4().hex
    total = len(jobs)
    _set_status(slug, step="extracting", status="running", progress=5, job_id=job_id,
                files_total=total, files_done=0, current_file=jobs[0][2])

    def run() -> None:
        results: List[dict] = []
        try:
            for position, (uid, saved_path, filename) in enumerate(jobs):
                if _generation(slug) != generation:
                    raise RuntimeError("workspace was deleted while indexing")

                # Each file owns a slice of the overall progress bar.
                base = 5 + int((position / total) * 90)
                span = max(1, int(90 / total))

                _set_status(slug, step="extracting", progress=base, job_id=job_id,
                            files_total=total, files_done=position, current_file=filename)
                parsed = parse_file(saved_path, filename)

                if not parsed.pages:
                    raise ValueError(f"No text could be extracted from {filename}")

                chunks_texts: List[str] = []
                chunk_meta: List[tuple] = []
                for page in parsed.pages:
                    cleaned = re.sub(r"\s+", " ", page.text).strip()
                    if not cleaned:
                        continue
                    for chunk_text in ENGINE.chunk_text(cleaned):
                        chunks_texts.append(chunk_text)
                        chunk_meta.append((page.number, filename))

                if not chunks_texts:
                    raise ValueError(
                        f"No usable text found in {filename}. For scanned files, "
                        "install OCR support with: brew install tesseract"
                    )

                _set_status(slug, step="chunking", progress=base + int(span * 0.6),
                            job_id=job_id, files_total=total, files_done=position,
                            current_file=filename)
                embeddings = ENGINE.embed_texts(chunks_texts, fit_corpus=chunks_texts)

                chunks_list: List[dict] = []
                for chunk_text, vector, (page_num, doc_name) in zip(
                    chunks_texts, embeddings, chunk_meta
                ):
                    chunks_list.append({
                        "id": uuid.uuid4().hex,
                        "text": chunk_text,
                        "page": page_num,
                        "document": doc_name,
                        "embedding": vector,
                    })

                _set_status(slug, step="preparing", progress=base + int(span * 0.9),
                            job_id=job_id, files_total=total, files_done=position,
                            current_file=filename)

                record = {
                    "id": uuid.uuid4().hex,
                    "filename": filename,
                    "kind": parsed.kind,
                    "label": parsed.label or filename,
                    "pages": parsed.page_count,
                    "chunks": len(chunks_list),
                    "characters": sum(len(c["text"]) for c in chunks_list),
                    "uploaded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "page_map": [p.to_dict() for p in parsed.pages],
                    "meta": parsed.meta or {},
                    "warnings": parsed.warnings or [],
                }
                index = ENGINE._load_index(slug) or ENGINE._blank_index(slug)
                index["documents"].append(record)
                index["chunks"].extend(chunks_list)
                backend = ENGINE.embedding_backend
                dim = len(chunks_list[0]["embedding"]) \
                    if chunks_list and chunks_list[0].get("embedding") else None
                if backend:
                    index["embedding_backend"] = backend
                if dim:
                    index["embedding_dim"] = dim
                ENGINE._save_json(ENGINE._index_path(slug), index)

                meta = ENGINE._load_meta(slug)
                ENGINE._save_json(ENGINE._meta_path(slug), meta.to_dict())

                results.append({
                    "filename": filename,
                    "kind": parsed.kind,
                    "kind_label": parsed.label,
                    "pages": parsed.page_count,
                    "chunks": len(chunks_list),
                    "characters": record["characters"],
                    "warnings": parsed.warnings,
                })

                _set_status(slug, step="extracting", progress=base + span, job_id=job_id,
                            files_total=total, files_done=position + 1, current_file=filename)

            summary = {
                "slug": slug,
                "filename": results[0]["filename"] if len(results) == 1 else f"{len(results)} files",
                "files": len(results),
                "documents": results,
                "chunks": sum(r["chunks"] for r in results),
                "characters": sum(r["characters"] for r in results),
                "warnings": [w for r in results for w in r.get("warnings", [])],
            }
            _set_status(slug, step="done", status="done", progress=100,
                        result=summary, job_id=job_id,
                        files_total=total, files_done=total)
        except Exception as exc:  # noqa: BLE001
            _set_status(slug, status="error", error=str(exc), job_id=job_id)
        finally:
            with UPLOAD_LOCK:
                for uid, _path, _name in jobs:
                    UPLOADS.pop(uid, None)
            with INDEXED_LOCK:
                INDEXED_UPLOADS.update(uid for uid, _p, _n in jobs)
            for _uid, path_on_disk, _name in jobs:
                try:
                    os.remove(path_on_disk)
                except OSError:
                    pass

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return jsonify({
        "slug": slug,
        "job_id": job_id,
        "status": "started",
        "files": total,
    })


@app.get("/api/index-status/<slug>")
def index_status(slug: str):
    if not ENGINE.get_workspace(slug):
        return jsonify({"error": "workspace not found"}), 404
    return jsonify(_get_status(slug))


@app.get("/api/workspaces/<slug>/documents")
def workspace_documents(slug: str):
    payload = ENGINE.document_representation(slug)
    if payload is None:
        return jsonify({"error": "workspace not found"}), 404
    return jsonify(payload)


@app.get("/api/workspaces/<slug>/conversation")
def workspace_conversation(slug: str):
    if not ENGINE.get_workspace(slug):
        return jsonify({"error": "workspace not found"}), 404
    msgs = ENGINE.get_conversation(slug)
    return jsonify({
        "messages": [m.to_dict() for m in msgs],
    })


@app.delete("/api/workspaces/<slug>/conversation")
def clear_conversation(slug: str):
    blocked = _reject_cross_origin()
    if blocked:
        return blocked
    if not ENGINE.get_workspace(slug):
        return jsonify({"error": "workspace not found"}), 404
    ENGINE.clear_conversation(slug)
    return jsonify({"cleared": slug})


@app.delete("/api/workspaces/<slug>/documents/<doc_id>")
def delete_document(slug: str, doc_id: str):
    blocked = _reject_cross_origin()
    if blocked:
        return blocked
    try:
        removed = ENGINE.delete_document(slug, doc_id)
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": str(exc)}), 500
    if not removed:
        return jsonify({"error": "document not found"}), 404
    _bump_generation(slug)
    return jsonify({"deleted": doc_id, "slug": slug})


@app.get("/api/ollama-models")
def ollama_models():
    try:
        import requests
        resp = requests.get(f"{OLLAMA_BASE}/api/tags", timeout=5)
        resp.raise_for_status()
        data = resp.json()
        chat_models: List[str] = []
        embedding_models: List[str] = []
        for m in data.get("models", []):
            name = m.get("name")
            if not name:
                continue
            capabilities = m.get("capabilities") or []
            details = m.get("details") or {}
            family = (details.get("family") or "").lower()
            if "embedding" in capabilities or family == "embedding":
                embedding_models.append(name)
            else:
                chat_models.append(name)
        return jsonify({
            "models": chat_models,
            "embedding_models": embedding_models,
            "ok": True,
        })
    except Exception:  # noqa: BLE001
        return jsonify({"models": [], "embedding_models": [], "ok": False}), 200


SYSTEM_PROMPT = """You are Filo, an offline study assistant. You must answer the user's
question using ONLY the retrieved document chunks provided below as context.
Ground every answer in the uploaded notes and cite page numbers like (p. 3)
where relevant.

STRICT RULES:
- Do NOT use your own knowledge, training data, or general facts.
- Do NOT answer from outside the retrieved chunks.
- If the answer is not found in the provided chunks, say exactly:
  "I couldn't find that in your uploaded notes."
- Do not invent facts, pages, or sources.
- Be concise and study-focused.

When the notes contain code, configuration or structured text, quote it
verbatim inside a fenced code block with its language tag, for example:

```python
def example():
    return 42
```

Do not rewrite or paraphrase code. If the question asks to show something,
reproduce it exactly as it appears in the notes.

Retrieved context:
{context}"""


def _build_context(results: List[dict]) -> str:
    return "\n\n".join(
        f"[Source: {r['document']} (p. {r['page']})]\n{r['text']}"
        for r in results
    )


@app.post("/api/chat")
def chat():
    blocked = _reject_cross_origin()
    if blocked:
        return blocked
    try:
        data = _json_body()
        slug = _string(data, "slug")
        message = _string(data, "message")
        model = _string(data, "model") or "lfm3:1.7b"
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if not slug or not message:
        return jsonify({"error": "slug and message are required"}), 400
    if not ENGINE.get_workspace(slug):
        return jsonify({"error": "workspace not found"}), 404

    results = ENGINE.retrieve(slug, message)
    context = _build_context(results) if results \
        else "No relevant document chunks found."

    sources = [
        {"document": r["document"], "page": r["page"], "score": r["score"],
         "text": r["text"][:300]}
        for r in results
    ]

    # Persist the user message so the conversation survives reloads.
    ENGINE.add_message(slug, "user", message)

    def generate():
        import requests as _requests
        yield f"event: sources\ndata: {json.dumps(sources)}\n\n"
        completed = False
        resp = None
        assistant_text = ""
        try:
            resp = _requests.post(
                f"{OLLAMA_BASE}/api/chat",
                json={
                    "model": model,
                    "stream": True,
                    "messages": [
                        {"role": "system",
                         "content": SYSTEM_PROMPT.format(context=context)},
                        {"role": "user", "content": message},
                    ],
                },
                timeout=120,
                stream=True,
            )
            if resp.status_code != 200:
                detail = ""
                try:
                    detail = resp.json().get("error", "")
                except Exception:  # noqa: BLE001
                    detail = (resp.text or "")[:200]
                if resp.status_code == 404:
                    msg = (f"model '{model}' is not installed — pull it with: "
                           f"ollama pull {model}")
                elif resp.status_code == 400:
                    msg = (f"model '{model}' cannot be used for chat: "
                           f"{detail or 'bad request'}")
                else:
                    msg = f"ollama returned {resp.status_code}: {detail}"
                yield f"event: error\ndata: {json.dumps({'error': msg, 'partial': True})}\n\n"
                return
            for line in resp.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if "message" in payload and "content" in payload["message"]:
                    token = payload["message"]["content"]
                    assistant_text += token
                    yield f"data: {json.dumps({'token': token})}\n\n"
                if payload.get("done"):
                    completed = True
                    break
            if completed:
                # Persist the assistant answer (with its sources) so the
                # conversation survives reloads.
                ENGINE.add_message(slug, "assistant", assistant_text, sources)
                yield f"event: done\ndata: {json.dumps({'sources': sources, 'complete': True})}\n\n"
            else:
                yield f"event: error\ndata: {json.dumps({'error': 'the model stream ended before completing', 'partial': True})}\n\n"
        except _requests.RequestException as exc:
            app.logger.warning("chat stream failed: %s", exc)
            yield ("event: error\ndata: " + json.dumps({
                "error": "Ollama is not reachable. Start it with `ollama serve` "
                         "and try again.",
                "partial": True,
            }) + "\n\n")
        finally:
            if resp is not None:
                try:
                    resp.close()
                except Exception:  # noqa: BLE001
                    pass

    return Response(generate(), mimetype="text/event-stream")


# ============================================================================
# error handlers
# ============================================================================

@app.errorhandler(404)
def not_found(_e):
    if request.path.startswith("/api/"):
        return jsonify({"error": "not found"}), 404
    return render_template("index.html"), 404


@app.errorhandler(400)
def bad_request(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": getattr(e, "description", "bad request")}), 400
    return render_template("index.html"), 400


@app.errorhandler(405)
def method_not_allowed(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": "method not allowed"}), 405
    return render_template("index.html"), 405


@app.errorhandler(413)
def too_large(_e):
    return jsonify({
        "error": f"upload exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit"
    }), 413


@app.errorhandler(500)
def server_error(_e):
    return jsonify({"error": "internal server error"}), 500


# ============================================================================
# server
# ============================================================================

def _sweep_stale_uploads() -> None:
    cutoff = time.time() - UPLOAD_TTL_SECONDS
    stale: List[tuple] = []
    with UPLOAD_LOCK:
        for uid, meta in UPLOADS.items():
            if meta.get("state") == "indexing":
                continue
            if meta.get("created_at", 0) < cutoff:
                stale.append((uid, meta.get("path")))
        for uid, _ in stale:
            UPLOADS.pop(uid, None)
    for _uid, path in stale:
        if path:
            try:
                os.remove(path)
            except OSError:
                pass


def _run() -> None:
    port = int(os.environ.get("FILO_PORT", "5000"))
    host = os.environ.get("FILO_HOST", "127.0.0.1")
    _sweep_orphan_upload_files()
    threading.Thread(target=_sweep_stale_uploads, daemon=True).start()
    try:
        app.run(host=host, port=port, debug=False, threaded=True, use_reloader=False)
    except OSError as exc:
        print("\n" + "=" * 62)
        print(f"  Filo could not start: port {port} is already in use.")
        print("")
        print("  Another Filo instance is probably still running.")
        print("  Stop it, then start Filo again:")
        print("")
        print(f"      lsof -ti tcp:{port} | xargs kill")
        print("")
        print("  Or run Filo on a different port:")
        print("")
        print(f"      FILO_PORT=5050 python3 app.py")
        print("=" * 62 + "\n")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    _run()
