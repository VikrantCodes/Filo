# Filo — Architecture

## Shape

Filo is three small layers with no framework in front of them:

```
┌──────────────────────────────────────────────────────────────┐
│  Browser — Vanilla HTML / CSS / JS                           │
│                                                              │
│  base.html shell · seven screen templates                    │
│  ui.js · api.js · router.js · app.js                         │
└───────────────────────────┬──────────────────────────────────┘
                            │  fetch + Server-Sent Events
┌───────────────────────────┴──────────────────────────────────┐
│  Flask — app.py                                              │
│                                                              │
│  page routes  ·  JSON API  ·  SSE chat  ·  upload registry   │
└───────┬──────────────────────────────────────┬───────────────┘
        │                                      │
┌───────┴───────────────┐         ┌────────────┴───────────────┐
│  rag_engine.py        │         │  document_parser.py        │
│  chunk · embed ·      │         │  one normalised Page[]     │
│  retrieve · persist   │         │  per file format           │
└───────┬───────────────┘         └────────────────────────────┘
        │
┌───────┴───────────────┐         ┌────────────────────────────┐
│  workspaces/<slug>/   │         │  Ollama (localhost:11434)  │
│  metadata.json        │         │  /api/chat  /api/embeddings│
│  index.json           │         └────────────────────────────┘
└───────────────────────┘
```

## The frontend

The browser code is four modules, each with one job:

| Module | Responsibility |
|---|---|
| `ui.js` | Presentation primitives: escaping, Markdown, code blocks with syntax highlighting, toasts, confirmations, formatting. |
| `api.js` | Every network call. Checks `res.ok`, unwraps the `{error}` envelope and throws, so a failed request can never look like an empty result. |
| `router.js` | The URL → screen table. The single source of truth: a hard reload and an in-app click both resolve through it. |
| `app.js` | The shell — state, workspaces, uploads, indexing, the reader, the chat, shortcuts, theme. |

There is exactly one implementation of each concern. The router owns
navigation, the API client owns the network, and `app.js` owns the state they
both read and write, so a route change can never leave two screens
disagreeing about what is loaded.

`router.js` resolves a path against a table of routes, asks the app for the
workspace a route needs, and only then shows the screen. A route whose
workspace does not exist falls back to the hub instead of rendering an empty
chat.

### Why the server has pages for every screen

Flask serves `index.html` for `/`, `/create`, `/processing`, `/hub`, `/chat`,
`/workspace/<slug>`, `/documents/<slug>` and
`/doc-viewer/<slug>/<doc_id>`. A hard reload on any of them boots the client
router with the right URL, and the browser's back button works because
navigation uses `history.pushState`.

`index.html` extends `base.html` — the shared shell holding the theme
bootstrap, the ambient 3D scene, the theme toggle and the script order — and
includes one file per screen from `templates/screens/`. The shell is
therefore defined once, and each screen is a self-contained fragment.

## The index

`workspaces/<slug>/index.json` is the whole knowledge base for one subject:

```json
{
  "slug": "compiler-design",
  "subject_name": "Compiler Design",
  "abbreviation": "CD",
  "embedding_backend": "ollama",
  "embedding_dim": 768,
  "documents": [
    {
      "id": "9f2c…",
      "filename": "lecture.pdf",
      "kind": "pdf",
      "pages": 12,
      "chunks": 34,
      "characters": 20871,
      "page_map": [{ "number": 1, "label": "Page 1", "meta": {} }],
      "meta": {},
      "warnings": []
    }
  ],
  "chunks": [
    {
      "id": "…",
      "text": "Lexical analysis is the first phase…",
      "page": 1,
      "document": "lecture.pdf",
      "document_id": "9f2c…",
      "embedding": [0.013, …]
    }
  ]
}
```

`metadata.json` mirrors the workspace-level fields so the hub can be rendered
without reading every index.

## Pipeline

### 1. Parse

`document_parser.parse_file()` turns any supported file into a list of
`Page` records. A page is a *logical* unit, not always a paper page:

| Format | One page is |
|---|---|
| PDF | one physical page |
| DOCX | the whole document |
| PPTX | one slide |
| XLSX / CSV | one sheet / one row block |
| HTML | the page body |
| EPUB | one document section |
| IPYNB | the whole notebook |
| Image | the OCR result |
| Code | the whole file |
| Markdown / text | one heading section (falling back to blank-line groups) |

The parser is the only place that knows file formats. Everything downstream
sees the same shape, which is why adding a format touches one function.

Splitting prose on its headings is what makes a lecture-notes file navigable:
a seven-section Markdown file becomes seven pages, each labelled with its
heading, so the reader's page rail lists real sections and a citation can
name the exact one.

### 2. Chunk

`rag_engine.chunk_text()` produces ~600-character chunks with a 100-character
overlap, preferring to cut on a paragraph or sentence boundary. Page numbers
survive the split, which is what makes citations possible.

Two rules protect code:

- **Indentation is preserved.** The parser and the indexer squeeze only the
  interior whitespace of a line; leading whitespace is left alone. Collapsing
  it would flatten every code block into one line.
- **A fenced block is never cut in half.** If one straddles the chunk
  boundary, the chunk ends after the closing fence so the block stays whole
  and can still be highlighted in the answer.

### 3. Embed

`rag_engine._embed_texts()` prefers Ollama's `nomic-embed-text` (768 dims).
If that model is missing or Ollama is down, it falls back to a pure-numpy
TF-IDF index.

The fallback is **atomic**: when an Ollama embedding call fails, the engine
switches its cached backend to TF-IDF, so a workspace never mixes vectors
from two different spaces. Retrieval also validates the stored dimension
against the index metadata and rebuilds in memory when they disagree.

### 4. Retrieve

`rag_engine.retrieve()` scores every chunk by cosine similarity and keeps the
top four — but only those above a per-backend relevance floor.

The two backends have very different score scales, which is why the floors
are separate:

| Backend | Unrelated pair | Related material | Floor |
|---|---|---|---|
| TF-IDF | ~0.00 | 0.15 – 0.60 | `0.08` |
| Ollama (`nomic-embed-text`) | 0.30 – 0.46 | 0.54 – 0.75 | `0.52` |

Measured on real notes, the Ollama floor cleanly separates the two groups:
relevant queries score 0.594 – 0.649, irrelevant ones 0.343 – 0.456.

A question that shares nothing with the notes therefore returns *no*
context, which is what lets the model honestly say it could not find the
answer rather than answering from four arbitrary excerpts.

### 5. Generate

`/api/chat` streams Ollama's `/api/chat` response straight through to the
browser as Server-Sent Events. The system prompt forbids inventing facts and
requires page citations. Exactly one terminal event is emitted: `done` for a
complete answer, `error` for a truncated one.

## Reading a document

The reader is one renderer with three modes, shared by the full-page reader
and the slide-over that opens beside a chat answer:

| Mode | What it shows |
|---|---|
| Scroll | Every page stacked, read top to bottom. |
| Page | One page at a time, with arrows and a `Page 2 / 7` label. |
| Spread | Two pages side by side, like an open book. |

Highlighting is resolved against the whole document rather than the page that
happens to be open. A citation excerpt is matched with whitespace-normalised
offsets, first as a whole and then as progressively shorter leading clauses;
the page carrying the **longest** match wins. Only that page is marked, so a
citation always projects into exactly one place.

## Why the upload id

The client never sees a filesystem path. `POST /api/upload` stores the file
under `uploads/` and returns an opaque `upload_id`; the server keeps the
path in a private registry. `POST /api/index/<slug>` takes the id and looks
the path up itself. A caller cannot ask Filo to index or delete an arbitrary
file on disk.

Both endpoints handle batches. An upload may carry many files at once, in any
mix of formats, and an index request may name many upload ids; the files are
then processed inside a single job so the UI receives one coherent progress
report rather than a race between several jobs.

Workspace slugs are validated against `^[a-z0-9][a-z0-9-]{0,80}$` and the
resolved directory is checked to be a direct child of the workspace root, so
`..` can never escape it.

## Concurrency

- One lock per workspace guards the read-modify-write of `index.json`.
- JSON writes go to a unique temp file and are moved into place with
  `os.replace`, so a crash mid-write cannot corrupt the index.
- Each workspace carries a generation counter. Deleting a workspace bumps
  the counter, which makes any in-flight indexing job abort instead of
  writing into a recreated workspace.

## Offline guarantees

- No fonts, scripts, stylesheets or images are fetched from a CDN. The page
  loads with the network unplugged.
- The only outbound calls are to Ollama, at `OLLAMA_BASE_URL`, which defaults
  to `localhost:11434`.
- The TF-IDF fallback means retrieval still works with no models installed.
