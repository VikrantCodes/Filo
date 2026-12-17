# Filo — your notes, indexed and cited

[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/flask-3.1-000000?style=flat-square&logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![Ollama](https://img.shields.io/badge/ollama-required-111111?style=flat-square&logo=ollama&logoColor=white)](https://ollama.com/)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square)](LICENSE)
[![Local only](https://img.shields.io/badge/network-local%20only-10b981?style=flat-square)](#security)

An offline-first document RAG assistant. Attach lecture notes, slides, source
code, spreadsheets or scans — in one batch, mixed formats and all — ask a
question, and get an answer that cites the exact page and passage it came
from. Click the citation and the reader opens on that page with the sentence
marked. Everything runs on your machine: no account, no telemetry, no cloud.

Built with **Flask**, **Vanilla HTML/CSS/JS**, **numpy** and **Ollama**.

```bash
git clone https://github.com/VikrantCodes/Filo.git
cd Filo
make install
ollama pull lfm3:1.7b
make run          # http://127.0.0.1:5000
```

| | |
|---|---|
| **Attach** | Any number of files at once, in any supported format, each removable before you commit |
| **Read** | A file rail for every document, a page rail, and three reading modes — continuous scroll, one page at a time, or a two-page spread. Highlights land at phrase, sentence, paragraph, line or page level. |
| **Ask** | Answers streamed from `lfm3:1.7b`, each one anchored to the page it came from. Clicking a citation opens a slide-over with the passage marked, and hands off to the full reader. |
| **Manage** | Remove a file with its chunks and embeddings, clear a chat session, or reset a subject outright |

## Screenshots

![The landing screen: the Filo wordmark, one line of intent and a single call to action](docs/ui/landing-light.png)

![The same landing screen in dark mode: the same layout, re-coloured from a token set](docs/ui/landing-dark.png)

![Create a subject: name it, then drop in files of any supported type](docs/ui/create-empty.png)

![Files attached: each one is a removable chip, so a mixed pile can be trimmed before indexing](docs/ui/create-filled.png)

![Indexing: a live checklist of Extracting, Chunking & embedding, Preparing and Ready](docs/ui/processing.png)

![The subject hub: every saved subject as a card with its abbreviation and file count](docs/ui/hub-light.png)

![The subject hub in dark mode](docs/ui/hub-dark.png)

![The file manager: files parsed, sections extracted, chunks embedded, characters indexed, and the embedding backend in use](docs/ui/documents.png)

![The page map expanded: one row per extracted page, with its chunk count](docs/ui/documents-open.png)

![The chat: Filo's welcome message, with the subject badge, model picker and file drawer in the header](docs/ui/chat-welcome.png)

![A grounded answer: prose, a syntax-highlighted code block with line numbers and a copy button, and a citation panel naming the source file, page and match score](docs/ui/chat-answer-light.png)

![The same answer in dark mode — every token colour is tuned per theme](docs/ui/chat-answer-dark.png)

![The landing screen at 390px: the card is anchored below the theme toggle so nothing overlaps](docs/ui/mobile-landing.png)

![The subject hub at 390px](docs/ui/mobile-hub.png)

![A streamed answer at 390px: the avatar sits beside the bubble, the citation panel spans underneath it](docs/ui/mobile-chat.png)

## Setup

Requires **Python 3.10+** and [Ollama](https://ollama.com) running on
`localhost:11434`.

```bash
git clone https://github.com/VikrantCodes/Filo.git
cd Filo
make install           # pip3 install -r requirements.txt
make install-dev       # ... plus Playwright, for the browser test suites

# A chat model for answers
ollama pull lfm3:1.7b

# Optional, for semantic embeddings (a TF-IDF fallback is built in)
ollama pull nomic-embed-text

make run               # http://127.0.0.1:5000
```

Optional OCR for scanned documents and images:

```bash
brew install tesseract
```

Check everything is wired up:

```bash
make doctor            # python · ollama · installed models · tesseract
```

> If port 5000 is busy, Filo prints the exact command to free it — or run
> `FILO_PORT=5050 python3 app.py`.

### Models

Filo talks to one Ollama server, so the backend is switched with environment
variables alone — no code changes.

| Role | Model | Notes |
|---|---|---|
| Chat | `lfm3:1.7b` (default) | Any Ollama chat model works. The picker in the chat header lists everything Ollama has installed, and the first is selected by default. |
| Embeddings | `nomic-embed-text` | 768 dimensions. Optional — retrieval falls back to a built-in TF-IDF index. |

```bash
export OLLAMA_BASE_URL=http://localhost:11434
export FILLO_EMBED_MODEL=nomic-embed-text
```

> **Why the fallback matters.** Filo keeps working with no models installed at
> all. The TF-IDF index is pure numpy, so parsing, chunking, citation and the
> whole UI are exercised without Ollama. Only the answer *generation* needs a
> chat model.
>
> **The fallback is atomic.** When an Ollama embedding call fails mid-run, the
> engine switches its cached backend to TF-IDF rather than mixing vectors from
> two different spaces. Retrieval also validates the stored dimension against
> the index metadata and rebuilds in memory when they disagree.

### Configuration

Every setting is an environment variable, so nothing needs to be edited in the
source.

| Variable | Default | Purpose |
|---|---|---|
| `FILO_HOST` | `127.0.0.1` | Bind address. Use `0.0.0.0` to expose on the LAN. |
| `FILO_PORT` | `5000` | Port. |
| `FILLO_MAX_UPLOAD_MB` | `50` | Largest accepted upload. |
| `FILLO_CHUNK_SIZE` | `500` | Characters per chunk. |
| `FILLO_CHUNK_OVERLAP` | `100` | Overlap between chunks. |
| `FILLO_TOP_K` | `6` | Chunks retrieved per question. |
| `FILLO_SEMANTIC_WEIGHT` | `0.65` | Share of the retrieval score from cosine similarity. |
| `FILLO_KEYWORD_WEIGHT` | `0.35` | Share of the retrieval score from the TF-IDF keyword score. |
| `FILLO_MIN_RELEVANCE_TFIDF` | `0.08` | Relevance floor for the TF-IDF backend. |
| `FILLO_MIN_RELEVANCE_OLLAMA` | `0.52` | Relevance floor for the Ollama backend. |
| `FILLO_EMBED_MODEL` | `nomic-embed-text` | Ollama embedding model. |
| `FILLO_OLLAMA_TIMEOUT` | `30` | Seconds before an **embedding** call times out. Chat uses its own 120s limit. |
| `FILLO_UPLOAD_TTL` | `3600` | Seconds before an un-indexed upload is swept. |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server. Applies to embeddings, status, model discovery and chat. |

> Every tuning knob except `FILO_HOST` and `FILO_PORT` is spelled `FILLO_…` with
> two Ls. A single-L `FILO_TOP_K` is silently ignored.

The full list, plus running Filo as a `launchd` service on macOS, is in
**[docs/deployment.md](docs/deployment.md)**.

## The seven screens

| Screen | Route | What it is for |
|---|---|---|
| **Landing** | `/` | The glass card, the `START` button, and your saved subjects — so returning to existing work takes one click. |
| **Create** | `/create` | Name the subject, then attach any number of files of any supported type in one go. Each attachment is a removable chip. Adding more files to an existing subject reuses this screen with the name locked. |
| **Processing** | `/processing` | A live checklist — Extracting Data → Chunking & Embedding → Preparing → Done — with a progress bar and a retry on failure. |
| **Subject hub** | `/hub` | Every saved subject as a card with its abbreviation and file count, plus the subject and file totals. |
| **Documents** | `/documents/<slug>` | Every indexed file with its type, size, page and chunk counts, an expandable page map, and a remove button. The totals strip is always in sync with the index. |
| **Document viewer** | `/doc-viewer/<slug>/<doc>` | A file rail for every document in the subject, a page rail, and the extracted text with the cited passage marked — switchable between phrase, sentence, paragraph, line or whole page. |
| **Chat** | `/chat?slug=<slug>` | Streamed answers with a citation panel, a code-block renderer, a model picker and the workspace switcher. |

Every screen has a real URL, so the browser's back button works and a deep
link resolves on a hard reload.

### Getting around

| | |
|---|---|
| **`/`** | Focus the chat input; on every other screen, jump to *Create*. |
| **`Esc`** | Abort a running answer, then return to the hub (or the landing page if there are no subjects yet). |
| **Theme** | The toggle in the top-right switches light/dark and is remembered in `localStorage`; it is applied before first paint, so there is no white flash on navigation. |
| **Delete** | Hover — or tab to — a subject card and press `×`. The card is confirmed before anything is removed. |

## Supported file types

`GET /api/supported-types` returns the live list, and the create screen's file
picker is driven from it.

| Category | Extensions |
|---|---|
| **PDF** | `.pdf` — text layer, or OCR when scanned |
| **Word** | `.docx` |
| **PowerPoint** | `.pptx` |
| **Spreadsheet** | `.xlsx`, `.csv`, `.tsv` |
| **Web** | `.html`, `.htm`, `.xhtml` |
| **E-book** | `.epub` |
| **Notebook** | `.ipynb` |
| **Images** | `.png`, `.jpg`, `.jpeg`, `.bmp`, `.gif`, `.tif`, `.tiff`, `.webp` — OCR |
| **Code** | `.py`, `.cpp`, `.c`, `.java`, `.js`, `.ts`, `.tsx`, `.go`, `.rs`, `.rb`, `.php`, `.swift`, `.kt`, `.cs`, `.scala`, `.sh`, `.sql`, `.css`, `.vue`, `.svelte`, `.dart`, `.ex`, … |
| **Text** | `.txt`, `.md`, `.markdown`, `.rst`, `.log`, `.tex`, `.json`, `.yaml`, `.yml`, `.xml`, `.toml`, `.ini`, `.env`, … |
| **By name** | `Dockerfile`, `Makefile`, `CMakeLists.txt`, `.gitignore`, `.editorconfig`, `LICENSE` |

Legacy binary formats (`.doc`, `.ppt`, `.xls`) are deliberately unsupported:
they need a conversion step that an offline tool should not depend on.

## How it works

```
  file ──▶ parse ──▶ chunk ──▶ embed ──▶ store
                          │                    │
                          │                    ▼
                    question ──▶ hybrid ──▶ top 6 chunks
                                     score       │
                                                ▼
                                      Ollama stream ──▶ answer + citations
```

1. **Parse** — every format is normalised into logical pages (a PDF page, a
   slide, a sheet, a code file). One parser, one shape, so adding a format
   touches one function.
2. **Chunk** — ~500 characters with 100-character overlap, cut on sentence
   boundaries, page numbers preserved.
3. **Embed** — Ollama's `nomic-embed-text` (768 dims), falling back to a
   pure-numpy TF-IDF index when it isn't available.
4. **Retrieve** — a **hybrid score**: `0.65 × cosine` + `0.35 × TF-IDF`, with
   a per-backend relevance floor so an unrelated question returns *nothing*
   rather than six arbitrary excerpts.
5. **Generate** — Ollama streams tokens straight through Flask as Server-Sent
   Events. The system prompt forbids inventing facts and requires page
   citations.

Full details in **[docs/architecture.md](docs/architecture.md)**.

### One page means one *logical* page

The parser is the only place that knows file formats. Everything downstream
sees the same `Page` record, which is what makes a citation like `(p. 3)`
meaningful for a PDF and a slide alike.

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
| Code / text | the whole file |

### Code survives the pipeline

Two things had to be right for code to arrive intact:

- **Indentation is preserved.** The parser and the indexer squeeze only the
  *interior* whitespace of a line; leading whitespace is left alone. Collapsing
  it would flatten every code block into one line.
- **A fenced block is never cut in half.** If one straddles a chunk boundary,
  the chunk ends after the closing fence, so the block stays whole and can
  still be highlighted in the answer.

The renderer then pulls fenced blocks out of the *raw* source first, highlights
and escapes each segment exactly once, and renders the surrounding prose
separately — so `n < 2` is never rendered as the literal text `n < 2`.

### Relevance has a floor, per backend

The two backends have very different score scales, which is why the floors are
separate.

| Backend | Unrelated pair | Related material | Floor |
|---|---|---|---|
| TF-IDF | ~0.00 | 0.15 – 0.60 | `0.08` |
| Ollama (`nomic-embed-text`) | 0.30 – 0.46 | 0.54 – 0.75 | `0.52` |

Measured on real notes, the Ollama floor cleanly separates the two groups:
relevant queries score 0.594 – 0.649, irrelevant ones 0.343 – 0.456.

A question that shares nothing with the notes therefore returns *no* context,
which is what lets the model honestly say it could not find the answer rather
than answering from six arbitrary excerpts.

## API

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/api/health` | Liveness check |
| `GET` | `/api/ollama-status` | Whether the model service is reachable |
| `GET` | `/api/supported-types` | Parseable extensions and labels |
| `GET` | `/api/workspaces` | List workspaces |
| `POST` | `/api/workspaces` | Create a workspace |
| `GET` | `/api/workspaces/<slug>` | Workspace detail and index stats |
| `DELETE` | `/api/workspaces/<slug>` | Delete a workspace and its index |
| `GET` | `/api/workspaces/<slug>/documents` | Document representation (parse + chunk map) |
| `DELETE` | `/api/workspaces/<slug>/documents/<doc_id>` | Remove one file with its chunks and embeddings |
| `GET` | `/api/workspaces/<slug>/conversation` | Chat history for a workspace |
| `DELETE` | `/api/workspaces/<slug>/conversation` | Clear the chat session, keeping the files |
| `POST` | `/api/upload` | Upload one or many files → opaque `upload_id`s |
| `POST` | `/api/index/<slug>` | Start indexing one file or a batch of them |
| `GET` | `/api/index-status/<slug>` | Index progress for a specific workspace |
| `GET` | `/api/index-status` | Index progress for the most recent job |
| `GET` | `/api/ollama-models` | Models Ollama has installed, split chat vs embedding |
| `POST` | `/api/chat` | SSE stream — tokens, `sources`, `done` |

The chat endpoint emits exactly one terminal event: `done` for a complete
answer, `error` for a truncated one.

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│  Browser — Vanilla HTML / CSS / JS                           │
│                                                              │
│  index.html shell · seven screen sections │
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

| Stage | What happens |
|---|---|
| `document_parser.py` | Every format normalised into `Page` records — PDF text or OCR, DOCX, PPTX slides, XLSX/CSV sheets, HTML, EPUB sections, notebooks, images, code, text. |
| `rag_engine.chunk_text` | ~500-character chunks, 100-character overlap, sentence boundaries, code fences kept whole. |
| `rag_engine._embed_texts` | Ollama `nomic-embed-text`, or the numpy TF-IDF fallback. The backend switch is atomic. |
| `rag_engine.retrieve` | Hybrid cosine + keyword score, a per-backend relevance floor, top 6 chunks. |
| `app.py` | Page routes, the JSON API, the upload registry, and the SSE chat stream. |
| `workspaces/<slug>/index.json` | The whole knowledge base for one subject: documents, page maps, chunks, vectors. |

```mermaid
flowchart LR
    F[Uploaded file] --> P[document_parser]
    P --> C[rag_engine.chunk_text]
    C --> E[rag_engine._embed_texts]
    E --> I[(index.json)]
    Q[Question] --> R[rag_engine.retrieve]
    I --> R
    R -->|top 6 chunks + scores| S[System prompt]
    S --> O[Ollama /api/chat]
    O -->|SSE tokens| B[Browser]
    I --> D[Document representation]
    D --> B
```

### Why the upload id

The client never sees a filesystem path. `POST /api/upload` stores the file
under `uploads/` and returns an opaque `upload_id`; the server keeps the path
in a private registry. `POST /api/index/<slug>` takes the id and looks the path
up itself. A caller cannot ask Filo to index or delete an arbitrary file on
disk.

Workspace slugs are validated against `^[a-z0-9][a-z0-9-]{0,80}$` and the
resolved directory is checked to be a direct child of the workspace root, so
`..` can never escape it.

### Concurrency

- One lock per workspace guards the read-modify-write of `index.json`.
- JSON writes go to a unique temp file and are moved into place with
  `os.replace`, so a crash mid-write cannot corrupt the index.
- Each workspace carries a generation counter. Deleting a workspace bumps the
  counter, which makes any in-flight indexing job abort instead of writing into
  a recreated workspace.
- Un-indexed uploads are swept after `FILLO_UPLOAD_TTL`, and orphan files left
  by a previous run are swept at startup.

## Offline guarantees

- No fonts, scripts, stylesheets or images are fetched from a CDN. The page
  loads with the network unplugged.
- The only outbound calls are to Ollama, at `OLLAMA_BASE_URL`, which defaults
  to `localhost:11434`.
- The TF-IDF fallback means retrieval still works with no models installed.

## Security

Filo is built for one trusted user on a personal machine.

- The client never sees a filesystem path. Uploads return an opaque `upload_id`;
  the server resolves it internally. A caller cannot make Filo read or delete
  an arbitrary file.
- Workspace slugs are validated against a strict pattern and the resolved path
  is checked to be a direct child of the workspace root, so `..` cannot escape
  it.
- CORS allows only local origins, and mutating requests additionally check the
  `Origin` header — CORS alone does not stop a browser from *sending* a request.
- All rendered text is HTML-escaped before any markup is added.
- Uploads are size-capped and filenames sanitised before being written.

> The API has **no authentication**. It binds to `127.0.0.1` by default, so it
> is not reachable from the network — do not expose it on a shared one.

## Project layout

```
Filo/
├── app.py                # Flask routes, API, SSE streaming, upload registry
├── rag_engine.py         # chunking, embeddings, retrieval, persistence
├── document_parser.py    # one normalised parser for every file format
├── requirements.txt
├── Makefile              # install · run · test · doctor · models · clean · reset
├── LICENSE
├── docs/
│   ├── architecture.md   # how the pieces fit together
│   ├── design.md         # the visual system, themes, the 3D layer
│   ├── deployment.md     # configuration, launchd, troubleshooting
│   └── ui/               # the screenshots used by this README
├── templates/
│   ├── base.html         # shared shell: theme, 3D scene, script order
│   ├── index.html        # extends base.html and includes the seven screens
│   └── screens/          # one template per screen
│       ├── landing.html
│       ├── create.html
│       ├── processing.html
│       ├── hub.html
│       ├── documents.html
│       ├── doc_viewer.html
│       └── chat.html
├── static/
│   ├── css/style.css     # theme tokens, 3D layer, components, highlighting
│   └── js/
│       ├── ui.js         # escaping, Markdown, code blocks, toasts, confirms
│       ├── api.js        # every network call, with consistent errors
│       ├── router.js     # URL → screen, the single source of truth
│       └── app.js        # state, screens, uploads, viewer, chat, shortcuts
├── tests/
│   ├── test_security.py  # security + contract regression suite
│   ├── crawl_ui.py       # drives the real UI in a browser
│   ├── audit_structure.py# routing, dead controls, visual sanity, index sync
│   ├── audit_layout.py   # overflow, overlap, contrast, syntax highlighting
│   ├── recrawl.py        # every screen in every state, both themes
│   ├── inspect_layout.py # renders any screen to ASCII art for review
│   ├── seed_demo.py      # seeds realistic demo workspaces
│   └── capture_readme_shots.py # regenerates docs/ui/
├── workspaces/<slug>/    # metadata.json + index.json (persisted)
└── uploads/              # transient; swept automatically
```

## Tests

Five suites cover the app from different angles. Start the server first
(`make run`), then:

```bash
make test        # 25  security + contract (paths, traversal, XSS, CORS)
make structure   # 59  routing, dead controls, visual sanity, index sync
make crawl       # 64  the real UI driven in Chromium
make layout      # 122 overflow, overlap, contrast, syntax highlighting
make recrawl     # 32  every screen in every state, both themes, both sizes
make verify      # all five
```

The browser suites measure what a user actually gets rather than what the
code looks like:

- **Hard reload on every route** — the client router must boot from the URL
  alone, with no in-memory state carried over.
- **Dead controls** — every visible button must change the page; a button
  that exists but was never wired up is a failure.
- **No external requests** — every request the page makes must go to the
  local server. A CDN font, a remote script or a telemetry beacon fails the
  run: the offline promise is the premise of the project, so it is asserted
  rather than assumed.
- **Visual sanity** — the conversation column must be centred, the avatar
  must sit *beside* the bubble rather than above it, and nothing may
  overflow the viewport.
- **Code integrity** — a known Markdown answer is pushed through the
  renderer and checked: the language is detected, every line is numbered,
  keywords and comments are highlighted, and the visible text is exactly the
  original — not mangled by the highlighter.
- **Sync** — the document screen is cross-checked against `index.json` on
  disk, so the representation can never drift from what was actually
  indexed.
- **Every state** — `make recrawl` walks each screen empty, populated,
  expanded and streaming, in both themes at desktop and mobile widths, and
  reports overflow, overlap, clipping, invisible text and console errors.
- **Error states** — a missing workspace, an unreachable API and an unknown
  path must all land somewhere sensible.
- **Layout** — nothing clipped, overlapping or off-screen; text contrast
  measured in both themes at desktop and mobile widths.
- **Syntax highlighting** — every token colour measured against its own
  code-block background, in light and dark.

### Regenerating the screenshots

```bash
make run                                       # in one terminal
python3.11 tests/seed_demo.py                 # three realistic subjects
python3.11 tests/capture_readme_shots.py       # writes docs/ui/
```

## Stack

Python 3.10+, Flask, flask-cors, numpy, requests, pypdf, pymupdf, python-docx,
python-pptx, openpyxl, beautifulsoup4, pandas, pillow, and Playwright for the
browser suites.

No container runtime is used or needed: the server, the parser, the index and
the tests all run natively.

## Licence

MIT — see [LICENSE](LICENSE).

## Project links

| | |
|---|---|
| **Repository** | [`VikrantCodes/Filo`](https://github.com/VikrantCodes/Filo) |
| **Issues** | [github.com/VikrantCodes/Filo/issues](https://github.com/VikrantCodes/Filo/issues) |
| **Clone** | `git clone https://github.com/VikrantCodes/Filo.git` |

Filo is free and open source under the MIT licence. Contributions are
welcome — open an issue describing the problem first, then send a pull
request against `main`. Every change should keep `make verify` green and
leave the offline guarantees intact: no CDN, no telemetry, no network calls
except to a local Ollama.
