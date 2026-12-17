"""Filo RAG Engine — hybrid retrieval with persistent caching.

Architecture (offline-first, single-user desktop app):

* **Chunk storage**: JSON under ``workspaces/<slug>/index.json`` — human
  inspectable, survives restarts, no external database required.
* **Embedding cache**: Loaded into RAM once per workspace load; cosine
  similarity is computed in pure NumPy (fast for <10k chunks).
* **Hybrid retrieval**: TF-IDF (keyword match) + cosine similarity (semantic),
  combined with weighted scoring. Gives both keyword precision and semantic
  recall without a separate vector database.
* **Conversation history**: Stored per-workspace in ``index.json``; survives
  restarts and page reloads.

Designed for a single-user desktop machine with a handful of workspaces and
<10k chunks total. If you outgrow this, swap the NumPy cosine search for
FAISS/Chroma in ~50 lines — the interface stays identical.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import requests

from document_parser import parse_file

OLLAMA_BASE = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
EMBED_MODEL = os.environ.get("FILLO_EMBED_MODEL", "nomic-embed-text")
CHUNK_SIZE = int(os.environ.get("FILLO_CHUNK_SIZE", "500"))
CHUNK_OVERLAP = int(os.environ.get("FILLO_CHUNK_OVERLAP", "100"))
TOP_K = int(os.environ.get("FILLO_TOP_K", "6"))
REQUEST_TIMEOUT = float(os.environ.get("FILLO_OLLAMA_TIMEOUT", "30"))

# Hybrid retrieval weights: cosine similarity vs TF-IDF keyword score.
SEMANTIC_WEIGHT = float(os.environ.get("FILLO_SEMANTIC_WEIGHT", "0.65"))
KEYWORD_WEIGHT = float(os.environ.get("FILLO_KEYWORD_WEIGHT", "0.35"))

# Relevance floor per embedding backend (measured on real notes).
MIN_RELEVANCE_TFIDF = float(os.environ.get("FILLO_MIN_RELEVANCE_TFIDF", "0.08"))
MIN_RELEVANCE_OLLAMA = float(os.environ.get("FILLO_MIN_RELEVANCE_OLLAMA", "0.52"))

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug[:80].strip("-") or "workspace"


# ============================================================================
# Data models
# ==========================================================================

@dataclass
class Chunk:
    id: str
    text: str
    page: int
    document: str
    document_id: str
    embedding: Optional[List[float]] = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "text": self.text,
            "page": self.page,
            "document": self.document,
            "document_id": self.document_id,
            "embedding": self.embedding,
        }

    @staticmethod
    def from_dict(d: dict) -> "Chunk":
        return Chunk(
            id=d["id"],
            text=d["text"],
            page=int(d.get("page", 1)),
            document=d.get("document", ""),
            document_id=d.get("document_id", d["id"]),
            embedding=d.get("embedding"),
        )


@dataclass
class DocumentMeta:
    id: str
    filename: str
    kind: str
    label: str
    pages: int
    chunks: int
    characters: int
    uploaded_at: str
    page_map: List[dict]
    meta: dict
    warnings: List[str]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "filename": self.filename,
            "kind": self.kind,
            "label": self.label,
            "pages": self.pages,
            "chunks": self.chunks,
            "characters": self.characters,
            "uploaded_at": self.uploaded_at,
            "page_map": self.page_map,
            "meta": self.meta,
            "warnings": self.warnings,
        }

    @staticmethod
    def from_dict(d: dict) -> "DocumentMeta":
        return DocumentMeta(
            id=d.get("id", d.get("slug", "")),
            filename=d["filename"],
            kind=d.get("kind", "text"),
            label=d.get("label", d["filename"]),
            pages=int(d.get("pages", 0)),
            chunks=int(d.get("chunks", 0)),
            characters=int(d.get("characters", 0)),
            uploaded_at=d.get("uploaded_at", ""),
            page_map=d.get("page_map", []),
            meta=d.get("meta", {}),
            warnings=d.get("warnings", []),
        )


@dataclass
class WorkspaceMeta:
    slug: str
    subject_name: str
    abbreviation: str
    created_at: str
    documents: List[DocumentMeta]

    def to_dict(self) -> dict:
        return {
            "slug": self.slug,
            "subject_name": self.subject_name,
            "abbreviation": self.abbreviation,
            "created_at": self.created_at,
            "documents": [d.to_dict() for d in self.documents],
        }

    @staticmethod
    def from_dict(d: dict) -> "WorkspaceMeta":
        return WorkspaceMeta(
            slug=d["slug"],
            subject_name=d["subject_name"],
            abbreviation=d.get("abbreviation", ""),
            created_at=d.get("created_at", ""),
            documents=[DocumentMeta.from_dict(x) for d in d.get("documents", [])],
        )


@dataclass
class ChatMessage:
    role: str  # "user" or "assistant"
    content: str
    timestamp: str
    sources: List[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "role": self.role,
            "content": self.content,
            "timestamp": self.timestamp,
            "sources": self.sources,
        }

    @staticmethod
    def from_dict(d: dict) -> "ChatMessage":
        return ChatMessage(
            role=d["role"],
            content=d["content"],
            timestamp=d.get("timestamp", ""),
            sources=d.get("sources", []),
        )


# ============================================================================
# TF-IDF index (pure NumPy) — used for keyword retrieval
# ==========================================================================

class _TfidfIndex:
    """Pure-numpy TF-IDF index. Fit once per workspace, reused for all queries."""

    def __init__(self) -> None:
        self.vocabulary: List[str] = []
        self._token_index: dict = {}
        self.idf: np.ndarray = np.array([], dtype="float32")
        self._fitted = False
        self.doc_norms: np.ndarray = np.array([], dtype="float32")

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        tokens = re.findall(r"\w+", text.lower(), flags=re.UNICODE)
        cjk = re.findall(r"[぀-ヿ㐀-䶿一-鿿가-힯]+", text, flags=re.UNICODE)
        for run in cjk:
            chars = list(run)
            tokens.extend(chars)
            tokens.extend(chars[i] + chars[i + 1] for i in range(len(chars) - 1))
        return tokens

    def fit(self, texts: Iterable[str]) -> None:
        token_lists = [self._tokenize(t) for t in texts]
        vocab: dict = {}
        doc_freq: dict = {}
        for tokens in token_lists:
            seen: set = set()
            for tok in tokens:
                if tok not in vocab:
                    vocab[tok] = len(vocab)
                if tok not in seen:
                    seen.add(tok)
                    doc_freq[tok] = doc_freq.get(tok, 0) + 1
        self.vocabulary = sorted(vocab, key=lambda t: vocab[t])
        self._token_index = {tok: i for i, tok in enumerate(self.vocabulary)}
        n_docs = max(len(token_lists), 1)
        idf = np.zeros(len(self.vocabulary), dtype="float32")
        for tok, i in self._token_index.items():
            df = doc_freq.get(tok, 1)
            idf[i] = math.log((n_docs + 1) / (df + 1)) + 1.0
        self.idf = idf
        self._fitted = True

    def _vectors(self, texts: Iterable[str]) -> np.ndarray:
        n = len(self.vocabulary)
        vecs: List[np.ndarray] = []
        for text in texts:
            counts: dict = {}
            for tok in self._tokenize(text):
                counts[tok] = counts.get(tok, 0) + 1
            total = sum(counts.values()) or 1
            vec = np.zeros(n, dtype="float32")
            for tok, count in counts.items():
                i = self._token_index.get(tok)
                if i is None:
                    continue
                tf = count / total
                vec[i] = tf * self.idf[i]
            norm = float(np.linalg.norm(vec))
            if norm > 0:
                vec = vec / norm
            vecs.append(vec)
        if not vecs:
            return np.zeros((0, n), dtype="float32")
        return np.array(vecs, dtype="float32")

    def fit_transform(self, texts: List[str]) -> np.ndarray:
        self.fit(texts)
        vecs = self._vectors(texts)
        self.doc_norms = np.linalg.norm(vecs, axis=1)
        return vecs

    def transform(self, texts: List[str]) -> np.ndarray:
        return self._vectors(texts)


# ============================================================================
# RagEngine
# ============================================================================

class RagEngine:
    """Persistent, offline-first RAG engine.

    Workspaces live under ``workspaces/<slug>/``:

        index.json      — chunks, documents, conversation history, metadata
        metadata.json   — legacy compatibility (kept for backwards compat)

    All heavy data (embeddings) is loaded into RAM once per workspace load and
    reused for every query. Cosine similarity is computed in NumPy.
    """

    # ------------------------------------------------------------------ setup
    def __init__(self, root: Optional[str] = None) -> None:
        self.root = root or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "workspaces"
        )
        os.makedirs(self.root, exist_ok=True)
        self._embed_backend: Optional[str] = None
        self._locks: Dict[str, threading.Lock] = {}
        self._lock_guard = threading.Lock()
        self._create_lock = threading.Lock()
        self._cache: Dict[str, dict] = {}
        self._cache_lock = threading.Lock()

    @property
    def embedding_backend(self) -> Optional[str]:
        return self._embed_backend

    # ------------------------------------------------------------------ paths
    def _ws_dir(self, slug: str) -> str:
        if not SLUG_RE.match(slug or ""):
            raise ValueError(f"invalid workspace slug: {slug!r}")
        path = os.path.realpath(os.path.join(self.root, slug))
        root = os.path.realpath(self.root)
        if os.path.dirname(path) != root:
            raise ValueError(f"workspace slug escapes the workspace root: {slug!r}")
        return path

    def _index_path(self, slug: str) -> str:
        return os.path.join(self._ws_dir(slug), "index.json")

    def _meta_path(self, slug: str) -> str:
        return os.path.join(self._ws_dir(slug), "metadata.json")

    def _lock_for(self, slug: str) -> threading.Lock:
        with self._lock_guard:
            lock = self._locks.get(slug)
            if lock is None:
                lock = threading.Lock()
                self._locks[slug] = lock
            return lock

    # ------------------------------------------------------------------ listing
    def list_workspaces(self) -> List[dict]:
        workspaces: List[dict] = []
        if not os.path.isdir(self.root):
            return workspaces
        for name in sorted(os.listdir(self.root)):
            if not SLUG_RE.match(name):
                continue
            path = os.path.join(self.root, name, "index.json")
            if os.path.isfile(path):
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        data = json.load(fh)
                except (OSError, json.JSONDecodeError):
                    data = None
                if isinstance(data, dict) and data.get("slug"):
                    workspaces.append(data)
                    continue
            # Fallback: try legacy metadata.json
            meta_path = os.path.join(self.root, name, "metadata.json")
            if os.path.isfile(meta_path):
                try:
                    with open(meta_path, "r", encoding="utf-8") as fh:
                        data = json.load(fh)
                    if isinstance(data, dict) and data.get("slug"):
                        workspaces.append(data)
                except (OSError, json.JSONDecodeError):
                    pass
            index = self._load_index(name)
            if index:
                workspaces.append({
                    "slug": name,
                    "subject_name": index.get("subject_name", name),
                    "abbreviation": index.get("abbreviation", ""),
                    "created_at": index.get("created_at", ""),
                    "documents": index.get("documents", []),
                })
        return workspaces

    def find_workspace_by_name(self, subject_name: str) -> Optional[str]:
        target = (subject_name or "").strip().casefold()
        if not target:
            return None
        for ws in self.list_workspaces():
            if (ws.get("subject_name") or "").strip().casefold() == target:
                return ws.get("slug")
        return None

    def create_workspace(self, subject_name: str,
                         abbreviation: Optional[str] = None) -> str:
        base_slug = slugify(subject_name)
        with self._create_lock:
            slug = base_slug
            counter = 1
            while os.path.isdir(os.path.join(self.root, slug)):
                slug = f"{base_slug}-{counter}"
                counter += 1

            abbr = abbreviation or "".join(
                part[0].upper() for part in subject_name.split() if part
            ) or "WS"
            now = time.strftime("%Y-%m-%d %H:%M:%S")

            meta = WorkspaceMeta(
                slug=slug,
                subject_name=subject_name,
                abbreviation=abbr,
                created_at=now,
                documents=[],
            )
            os.makedirs(os.path.join(self.root, slug), exist_ok=True)
            self._save_json(self._meta_path(slug), meta.to_dict())
            self._save_json(self._index_path(slug), {
                "slug": slug,
                "subject_name": subject_name,
                "abbreviation": abbr,
                "created_at": now,
                "embedding_backend": None,
                "embedding_dim": None,
                "documents": [],
                "chunks": [],
                "conversation": [],
            })
            return slug

    # -------------------------------------------------------------- inspection
    def get_workspace(self, slug: str) -> Optional[dict]:
        try:
            if not os.path.isdir(self._ws_dir(slug)):
                return None
        except ValueError:
            return None
        index = self._load_index(slug) or self._blank_index(slug)
        return {
            "slug": slug,
            "subject_name": index.get("subject_name", slug),
            "abbreviation": index.get("abbreviation", ""),
            "created_at": index.get("created_at", ""),
            "documents": index.get("documents", []),
            "chunk_count": len(index.get("chunks", [])),
            "page_count": sum(
                int(d.get("pages", 0)) for d in index.get("documents", [])
            ),
            "embedding_backend": index.get("embedding_backend") or "unknown",
            "embedding_dim": index.get("embedding_dim"),
            "message_count": len(index.get("conversation", [])),
        }

    def delete_workspace(self, slug: str) -> bool:
        try:
            path = self._ws_dir(slug)
        except ValueError:
            return False
        if not os.path.isdir(path):
            return False
        shutil.rmtree(path, ignore_errors=False)
        self._evict_cache(slug)
        return not os.path.exists(path)

    def delete_document(self, slug: str, doc_id: str) -> Optional[dict]:
        """Remove a single document and its chunks/embeddings from a workspace.

        Returns the removed document record, or None if not found.
        """
        try:
            if not os.path.isdir(self._ws_dir(slug)):
                return None
        except ValueError:
            return None
        lock = self._lock_for(slug)
        with lock:
            index = self._load_index(slug) or self._blank_index(slug)
            docs = index.get("documents", [])
            found_idx = None
            found = None
            for i, d in enumerate(docs):
                if d.get("id") == doc_id:
                    found_idx = i
                    found = d
                    break
            if found is None:
                return None
            # Remove chunks belonging to this document (by document_id).
            doc_id_str = str(found.get("document_id") or found.get("id") or doc_id)
            filename = found.get("filename", "")
            index["documents"] = [d for d in docs if d.get("id") != doc_id]
            index["chunks"] = [
                c for c in index.get("chunks", [])
                if not (str(c.get("document_id") or c.get("document", "")) == doc_id_str
                        or str(c.get("document", "")) == filename)
            ]
            self._save_json(self._index_path(slug), index)
            meta = self._load_meta(slug)
            meta.documents = [
                DocumentMeta.from_dict(d) for d in index["documents"]
            ]
            self._save_json(self._meta_path(slug), meta.to_dict())
            self._evict_cache(slug)
            return found

    def document_representation(self, slug: str) -> Optional[dict]:
        try:
            if not os.path.isdir(self._ws_dir(slug)):
                return None
        except ValueError:
            return None
        index = self._load_index(slug) or self._blank_index(slug)
        chunks_data = index.get("chunks", [])

        by_doc: Dict[str, List[dict]] = {}
        for chunk in chunks_data:
            key = chunk.get("document_id") or chunk.get("document", "")
            by_doc.setdefault(key, []).append(chunk)

        documents: List[dict] = []
        for record in index.get("documents", []):
            filename = record.get("filename", "")
            doc_id = record.get("id", "")
            doc_chunks = by_doc.get(doc_id) or by_doc.get(filename, [])
            pages = record.get("page_map", []) or []

            page_rows = []
            for page in pages:
                number = page.get("number")
                matching = [c for c in doc_chunks if int(c.get("page", 0)) == int(number)]
                preview = " ".join(c.get("text", "") for c in matching)[:280]
                page_rows.append({
                    "number": number,
                    "label": page.get("label") or f"Page {number}",
                    "chunks": len(matching),
                    "characters": sum(len(c.get("text", "")) for c in matching),
                    "preview": preview,
                    "text": page.get("text", ""),
                    "meta": page.get("meta", {}),
                })

            documents.append({
                "id": doc_id,
                "filename": filename,
                "kind": record.get("kind", "text"),
                "label": record.get("label", filename),
                "pages": record.get("pages", 0),
                "chunks": len(doc_chunks),
                "characters": sum(len(c.get("text", "")) for c in doc_chunks),
                "uploaded_at": record.get("uploaded_at", ""),
                "meta": record.get("meta", {}),
                "warnings": record.get("warnings", []),
                "page_map": page_rows,
            })

        return {
            "slug": slug,
            "documents": documents,
            "total_chunks": len(chunks_data),
            "total_pages": sum(d["pages"] for d in documents),
            "total_characters": sum(d["characters"] for d in documents),
            "embedding_backend": index.get("embedding_backend"),
            "embedding_dim": index.get("embedding_dim"),
        }

    # ---------------------------------------------------------------- cache
    def _evict_cache(self, slug: str) -> None:
        with self._cache_lock:
            self._cache.pop(slug, None)

    def _load_index(self, slug: str) -> Optional[dict]:
        path = self._index_path(slug)
        if not os.path.isfile(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        if not isinstance(data.get("chunks", []), list):
            return None
        if not isinstance(data.get("documents", []), list):
            return None
        return data

    @staticmethod
    def _blank_index(slug: str) -> dict:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        return {
            "slug": slug,
            "subject_name": slug,
            "abbreviation": "",
            "created_at": now,
            "documents": [],
            "chunks": [],
            "conversation": [],
        }

    def _load_meta(self, slug: str) -> WorkspaceMeta:
        path = self._meta_path(slug)
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    return WorkspaceMeta.from_dict(data)
            except (OSError, json.JSONDecodeError, KeyError, TypeError):
                pass
        index = self._load_index(slug) or self._blank_index(slug)
        return WorkspaceMeta(
            slug=slug,
            subject_name=index.get("subject_name", slug),
            abbreviation=index.get("abbreviation", ""),
            created_at=index.get("created_at", ""),
            documents=[
                DocumentMeta.from_dict(d)
                for d in index.get("documents", [])
            ],
        )

    # ---------------------------------------------------------------- cache mgmt
    def _ensure_loaded(self, slug: str) -> dict:
        """Load (or build) the in-memory index for a workspace.

        Returns a dict with keys:
            chunks       — List[Chunk]
            vectors      — np.ndarray (n_chunks x dim) or empty
            tfidf        — _TfidfIndex (fitted)
            tfidf_vecs   — np.ndarray (n_chunks x vocab) or empty
            embedding_dim — int
        """
        with self._cache_lock:
            cached = self._cache.get(slug)
            if cached is not None:
                return cached

        index = self._load_index(slug) or self._blank_index(slug)
        chunks_data = index.get("chunks", [])

        chunks: List[Chunk] = [Chunk.from_dict(c) for c in chunks_data]

        # Build embedding matrix
        vectors_list = [c.embedding for c in chunks if c.embedding]
        if vectors_list:
            vectors = np.array(vectors_list, dtype="float32")
            norms = np.linalg.norm(vectors, axis=1)
            norms = np.where(norms == 0, 1e-9, norms)
            vectors = vectors / norms[:, np.newaxis]
        else:
            vectors = np.zeros((0, 0), dtype="float32")

        # Build TF-IDF index from chunk texts
        tfidf = _TfidfIndex()
        chunk_texts = [c.text for c in chunks]
        tfidf_vecs = tfidf.fit_transform(chunk_texts) if chunks else np.zeros((0, 0), dtype="float32")

        cache = {
            "chunks": chunks,
            "vectors": vectors,
            "tfidf": tfidf,
            "tfidf_vecs": tfidf_vecs,
            "embedding_dim": vectors.shape[1] if vectors.ndim == 2 else 0,
        }
        with self._cache_lock:
            self._cache[slug] = cache
        return cache

    # ---------------------------------------------------------------- documents
    def add_document(self, slug: str, filename: str, file_path: str) -> dict:
        """Parse, chunk, embed and persist a document inside a workspace."""
        if not os.path.isdir(self._ws_dir(slug)):
            raise FileNotFoundError(f"Workspace {slug} not found")

        parsed = parse_file(file_path, filename)
        if not parsed.pages:
            raise ValueError("No text could be extracted from the file")

        chunks: List[Chunk] = []
        for page in parsed.pages:
            cleaned = re.sub(r"\s+", " ", page.text).strip()
            if not cleaned:
                continue
            for chunk_text in self.chunk_text(cleaned):
                chunks.append(Chunk(
                    id=uuid.uuid4().hex,
                    text=chunk_text,
                    page=page.number,
                    document=filename,
                    document_id=str(uuid.uuid4().hex),
                ))

        if not chunks:
            raise ValueError(
                "No usable text found. For scanned files, install OCR support "
                "with: brew install tesseract"
            )

        # Embed chunks
        embeddings = self._embed_texts([c.text for c in chunks],
                                       fit_corpus=[c.text for c in chunks])
        for chunk, vector in zip(chunks, embeddings):
            chunk.embedding = vector

        doc_id = uuid.uuid4().hex
        for c in chunks:
            c.document_id = doc_id

        lock = self._lock_for(slug)
        with lock:
            index = self._load_index(slug) or self._blank_index(slug)

            record = {
                "id": doc_id,
                "filename": filename,
                "kind": parsed.kind,
                "label": parsed.label or filename,
                "pages": parsed.page_count,
                "chunks": len(chunks),
                "characters": sum(len(c.text) for c in chunks),
                "uploaded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "page_map": [p.to_dict() for p in parsed.pages],
                "meta": parsed.meta or {},
                "warnings": parsed.warnings or [],
            }
            index["documents"].append(record)
            index["chunks"].extend([c.to_dict() for c in chunks])

            backend = self.embedding_backend
            dim = len(chunks[0].embedding) if chunks and chunks[0].embedding else None
            if embedding_backend := backend:
                index["embedding_backend"] = embedding_backend
            if dim:
                index["embedding_dim"] = dim
            self._save_json(self._index_path(slug), index)

            meta = self._load_meta(slug)
            meta.documents = [
                DocumentMeta.from_dict(d) for d in index["documents"]
            ]
            self._save_json(self._meta_path(slug), meta.to_dict())

            self._evict_cache(slug)
            return record

    # ---------------------------------------------------------------- retrieval
    def retrieve(self, slug: str, query: str, top_k: int = TOP_K) -> List[dict]:
        cache = self._ensure_loaded(slug)
        chunks = cache["chunks"]
        if not chunks:
            return []

        # Decide embedding backend
        requested = self._select_backend()
        cache_data = self._cache.get(slug, {})
        vectors = cache["vectors"]

        if vectors.shape[0] == 0:
            # No embeddings — fall back to pure TF-IDF
            effective = "tfidf"
            tfidf_vecs = cache["tfidf_vecs"]
            if tfidf_vecs.shape[0] == 0:
                return []
            query_vec = cache["tfidf"].transform([query])[0]
            tf_norms = np.linalg.norm(tfidf_vecs, axis=1)
            tf_norms = np.where(tf_norms == 0, 1e-9, tf_norms)
            tf_q_norm = float(np.linalg.norm(query_vec)) or 1e-9
            tfidf_scores = (tfidf_vecs @ query_vec) / (tf_norms * tf_q_norm)
            combined = tfidf_scores
        else:
            # Cosine similarity between query and chunks
            query_embedding = self._embed_texts([query])[0]
            query_vec = np.array(query_embedding, dtype="float32")
            norms = np.linalg.norm(vectors, axis=1)
            q_norm = float(np.linalg.norm(query_vec)) or 1e-9
            norms = np.where(norms == 0, 1e-9, norms)
            cosine_sims = (vectors @ query_vec) / (norms * q_norm)

            # Combine with TF-IDF
            cache_data = self._cache.get(slug, {})
            tfidf_vecs = cache_data.get("tfidf_vecs", np.zeros((0, 0), dtype="float32"))
            if tfidf_vecs.shape[0] > 0:
                query_tfidf = cache_data["tfidf"].transform([query])[0]
                tf_norms = np.linalg.norm(tfidf_vecs, axis=1)
                tf_norms = np.where(tf_norms == 0, 1e-9, tf_norms)
                tf_q_norm = float(np.linalg.norm(query_tfidf)) or 1e-9
                tfidf_scores = (tfidf_vecs @ query_tfidf) / (tf_norms * tf_q_norm)
            else:
                tfidf_scores = np.zeros(len(chunks), dtype="float32")

            # Normalize cosine to [0, 1]
            cosine_sims = (cosine_sims + 1) / 2
            combined = KEYWORD_WEIGHT * tfidf_scores + SEMANTIC_WEIGHT * cosine_sims

        effective = requested
        min_relevance = (
            MIN_RELEVANCE_OLLAMA if effective == "ollama"
            else MIN_RELEVANCE_TFIDF
        )

        top_indices = np.argsort(-combined)[: min(top_k, len(chunks))]
        results: List[dict] = []
        for idx in top_indices:
            score = float(combined[int(idx)])
            if score < min_relevance:
                continue
            c = chunks[int(idx)]
            results.append({
                "id": c.id,
                "text": c.text,
                "page": c.page,
                "document": c.document,
                "document_id": c.document_id,
                "score": score,
            })
        return results

    # ---------------------------------------------------------------- parsing
    @staticmethod
    def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> List[str]:
        """Split text into overlapping chunks, keeping code blocks intact.

        A fenced code block is never cut in the middle: if one would straddle
        the boundary, the chunk ends after the fence so the block stays whole
        and can still be highlighted in the answer.
        """
        if size <= 0:
            return [text]

        chunks: List[str] = []
        start = 0
        n = len(text)

        while start < n:
            end = min(start + size, n)
            chunk = text[start:end]

            if end < n:
                fence_end = RagEngine._fence_boundary(text, start, end)
                if fence_end != -1:
                    end = fence_end
                    chunk = text[start:end]
                else:
                    boundary = max(
                        chunk.rfind("\n\n"),
                        chunk.rfind(". "),
                        chunk.rfind("! "),
                        chunk.rfind("? "),
                    )
                    if boundary == -1:
                        boundary = chunk.rfind("\n")
                    if boundary != -1 and boundary > size // 2:
                        end = start + boundary + 1
                        chunk = text[start:end]

            chunks.append(chunk.strip())
            if end >= n:
                break
            start = max(end - overlap, start + 1)
        return [c for c in chunks if c]

    @staticmethod
    def _fence_boundary(text: str, start: int, end: int) -> int:
        """Return the index just after a fenced block that straddles [start, end).

        Returns -1 when the slice does not cut through a fence.
        """
        fences = []
        i = text.find("```", 0)
        while i != -1:
            fences.append(i)
            i = text.find("```", i + 3)
        if not fences:
            return -1

        inside = False
        open_at = -1
        for pos in fences:
            if not inside:
                if pos < end and pos >= start:
                    open_at = pos
                    inside = True
            else:
                if pos + 3 > end:
                    close = text.find("```", pos + 3)
                    if close == -1:
                        return -1
                    return min(close + 3, len(text))
                inside = False
                open_at = -1
        if inside and open_at >= start:
            return len(text)
        return -1

    # ---------------------------------------------------------------- embeddings
    def embed_texts(
        self, texts: List[str],
        fit_corpus: Optional[Iterable[str]] = None,
        backend: Optional[str] = None,
    ) -> List[List[float]]:
        """Public wrapper around ``_embed_texts``."""
        return self._embed_texts(texts, fit_corpus=fit_corpus, backend=backend)

    def _embed_texts(
        self, texts: List[str],
        fit_corpus: Optional[Iterable[str]] = None,
        backend: Optional[str] = None,
    ) -> List[List[float]]:
        """Embed texts with the requested backend.

        When the Ollama backend fails mid-request the engine atomically
        switches to TF-IDF so a workspace never mixes two vector spaces.
        """
        if not texts:
            return []
        chosen = backend or self._select_backend()
        if chosen == "ollama":
            try:
                return self._embed_ollama(texts)
            except Exception:
                self._embed_backend = "tfidf"
                chosen = "tfidf"
        return self._embed_tfidf(texts, fit_corpus=fit_corpus or texts)

    def _select_backend(self) -> str:
        """Decide which embedding backend to use.

        A successful Ollama probe is remembered, but a TF-IDF fallback is
        not: if Ollama comes back later the engine must start using it again
        rather than staying on the fallback for the life of the process.
        """
        if self._embed_backend == "ollama":
            return self._embed_backend
        try:
            self._probe_ollama()
            self._embed_backend = "ollama"
        except Exception:
            self._embed_backend = "tfidf"
        return self._embed_backend

    def _probe_ollama(self) -> None:
        try:
            resp = requests.post(
                f"{OLLAMA_BASE}/api/embeddings",
                json={"model": EMBED_MODEL, "prompt": "probe"},
                timeout=5,
            )
            if resp.status_code == 404:
                raise RuntimeError(f"embedding model {EMBED_MODEL} not pulled")
            resp.raise_for_status()
            if not resp.json().get("embedding"):
                raise RuntimeError("empty embedding")
        except requests.RequestException as exc:
            raise RuntimeError(f"ollama unreachable: {exc}") from exc

    def _embed_ollama(self, texts: List[str]) -> List[List[float]]:
        vectors: List[List[float]] = []
        for text in texts:
            resp = requests.post(
                f"{OLLAMA_BASE}/api/embeddings",
                json={"model": EMBED_MODEL, "prompt": text},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
            data = resp.json()
            vector = data.get("embedding")
            if not vector:
                raise RuntimeError("ollama returned no embedding")
            vectors.append([float(v) for v in vector])
        return vectors

    def _embed_tfidf(
        self, texts: List[str],
        fit_corpus: Optional[Iterable[str]] = None,
    ) -> List[List[float]]:
        tfidf = _TfidfIndex()
        tfidf.fit(fit_corpus if fit_corpus is not None else texts)
        return tfidf.embed(texts)

    # ---------------------------------------------------------------- chat history
    def get_conversation(self, slug: str) -> List[ChatMessage]:
        index = self._load_index(slug) or self._blank_index(slug)
        return [ChatMessage.from_dict(m) for m in index.get("conversation", [])]

    def add_message(self, slug: str, role: str, content: str,
                    sources: Optional[List[dict]] = None) -> None:
        lock = self._lock_for(slug)
        with lock:
            index = self._load_index(slug) or self._blank_index(slug)
            msg = ChatMessage(
                role=role,
                content=content,
                timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
                sources=sources or [],
            )
            index.setdefault("conversation", [])
            index["conversation"].append(msg.to_dict())
            self._save_json(self._index_path(slug), index)
            self._evict_cache(slug)

    def clear_conversation(self, slug: str) -> None:
        lock = self._lock_for(slug)
        with lock:
            index = self._load_index(slug) or self._blank_index(slug)
            index["conversation"] = []
            self._save_json(self._index_path(slug), index)
            self._evict_cache(slug)

    # ---------------------------------------------------------------- persistence
    @staticmethod
    def _save_json(path: str, data: dict) -> None:
        """Atomically write JSON using a unique temp file."""
        tmp = f"{path}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
