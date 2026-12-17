# Filo — Running and deploying

## Requirements

- macOS (Linux and Windows work too)
- Python 3.10+
- [Ollama](https://ollama.com) on `http://localhost:11434`
- Optional: `brew install tesseract` for OCR on scanned documents and images

## First run

```bash
git clone https://github.com/VikrantCodes/Filo.git
cd Filo
make install          # or: pip3 install -r requirements.txt

# The default chat model
ollama pull lfm3:1.7b

# Optional, for semantic embeddings (a TF-IDF fallback is built in)
ollama pull nomic-embed-text

make run              # http://127.0.0.1:5000
```

Check that everything is wired up:

```bash
make doctor
```

## Configuration

Every setting is an environment variable, so nothing needs to be edited in
the source.

| Variable | Default | Purpose |
|---|---|---|
| `FILO_HOST` | `127.0.0.1` | Bind address. Use `0.0.0.0` to expose on the LAN. |
| `FILO_PORT` | `5000` | Port. |
| `FILLO_MAX_UPLOAD_MB` | `50` | Largest accepted upload. |
| `FILLO_CHUNK_SIZE` | `500` | Characters per chunk. |
| `FILLO_CHUNK_OVERLAP` | `100` | Overlap between chunks. |
| `FILLO_TOP_K` | `6` | Chunks retrieved per question. |
| `FILLO_SEMANTIC_WEIGHT` | `0.65` | Share of the retrieval score taken from cosine similarity. |
| `FILLO_KEYWORD_WEIGHT` | `0.35` | Share of the retrieval score taken from the TF-IDF keyword score. |
| `FILLO_MIN_RELEVANCE_TFIDF` | `0.08` | Similarity floor for the TF-IDF backend. |
| `FILLO_MIN_RELEVANCE_OLLAMA` | `0.52` | Similarity floor for the Ollama backend. |
| `FILLO_EMBED_MODEL` | `nomic-embed-text` | Ollama embedding model. |
| `FILLO_OLLAMA_TIMEOUT` | `30` | Seconds before an **embedding** call times out. Chat uses its own 120s limit. |
| `FILLO_UPLOAD_TTL` | `3600` | Seconds before an un-indexed upload is swept. |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server. Applies to embeddings, status, model discovery and chat. |

> Every tuning knob except `FILO_HOST` and `FILO_PORT` is spelled `FILLO_…` with two
> Ls, matching the `FILLO` prefix used by the engine. A single-L `FILO_CHUNK_SIZE`
> is silently ignored.

```bash
FILO_PORT=5050 FILLO_MAX_UPLOAD_MB=200 python3 app.py
```

## If the port is busy

Filo prints the exact command to free it instead of failing silently:

```
  Filo could not start: port 5000 is already in use.

      lsof -ti tcp:5000 | xargs kill

  Or run Filo on a different port:

      FILO_PORT=5050 python3 app.py
```

## Running as a service (launchd)

```bash
mkdir -p ~/Library/LaunchAgents
cat > ~/Library/LaunchAgents/com.filo.local.plist <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.filo.local</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/local/bin/python3</string>
    <string>/path/to/Filo/app.py</string>
  </array>
  <key>WorkingDirectory</key>
  <string>/path/to/Filo</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>/tmp/filo.log</string>
  <key>StandardErrorPath</key><string>/tmp/filo.err</string>
</dict>
</plist>
PLIST

launchctl load ~/Library/LaunchAgents/com.filo.local.plist
```

Ollama must be running too. If it is installed as an app it starts with
macOS; otherwise add a second `launchd` job for `ollama serve`.

## Operating

```bash
make models     # what Ollama has installed
make doctor     # python + ollama + tesseract status
make test       # the security and contract suite
make verify     # every suite (the server must be running)
make clean      # clear caches and stray uploads
make reset      # delete every indexed workspace
```

## Troubleshooting

**"ollama unreachable" in chat**
`ollama serve` is not running, or the model name is wrong. Run
`make models` and pick one of the names it prints.

**Answers say the information is not in the notes**
This is the grounding working. Either the question is unrelated to the
uploaded files, or the relevance floor is too high for your material. Try
lowering `FILLO_MIN_RELEVANCE_OLLAMA` to `0.35`.

**A relevant question finds nothing**
The two backends have very different score scales, which is why the floors
are separate. TF-IDF scores an unrelated pair near `0.0`; Ollama's embedding
model sits around `0.30–0.45` for unrelated English and `0.55+` for related
material. The default floors are `0.08` (TF-IDF) and `0.52` (Ollama). If
your notes use unusual phrasing, lower the Ollama floor.

**A setting has no effect**
Check the spelling. Everything except `FILO_HOST` and `FILO_PORT` uses the
`FILLO_…` prefix with two Ls — `FILLO_TOP_K`, not `FILO_TOP_K`. An unknown
variable is ignored without warning.

**Scanned PDFs and images come back empty**
OCR is missing. Install it with `brew install tesseract` and re-upload.

**The first embedding call is slow**
Ollama loads the model on first use. Later calls are fast.

**Indexing appears stuck**
Check `GET /api/index-status/<slug>` — the `step` field says which phase is
running. Large PDFs take the longest in `chunking`.

## Security notes

Filo is designed for a single trusted user on a personal machine.

- It binds to `127.0.0.1` by default, so it is not reachable from the network.
- CORS allows only local origins.
- The API has no authentication — do not expose it on a shared network.
- Uploads are size-capped and filenames are sanitised before being written.
- Workspace slugs are validated and cannot escape the workspaces directory.
