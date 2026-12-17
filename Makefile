# Use the first interpreter that can actually import the app's dependencies,
# so `make` works whether the project lives in a venv or a system Python.
PYTHON ?= $(shell for p in python3.13 python3.12 python3.11 python3.10 python3; do \
  command -v $$p >/dev/null 2>&1 && $$p -c "import flask" 2>/dev/null && echo $$p && break; \
done || echo python3)
PIP    ?= $(PYTHON) -m pip
PORT   ?= 5000

.PHONY: help install install-dev test security crawl structure layout inspect recrawl documents verify run dev clean reset models doctor

help:
	@echo "Filo — Your Offline Study Assistant"
	@echo ""
	@echo "  make install    Install runtime dependencies"
	@echo "  make install-dev  Install runtime + test dependencies"
	@echo "  make run        Start Filo on http://127.0.0.1:$(PORT)"
	@echo "  make test       Security + contract regression suite"
	@echo "  make crawl      Drive the real UI in a browser"
	@echo "  make structure  Routing, dead controls, visual sanity, index sync"
	@echo "  make layout     Overflow, overlap, contrast, syntax highlighting"
	@echo "  make recrawl    Every screen in every state, both themes, both sizes"
	@echo "  make documents  Document management and session clearing"
	@echo "  make reading    Reading modes, citation projection, ingestion feedback"
	@echo "  make inspect    Render any screen as ASCII art for review"
	@echo "  make verify     Run every suite (server must be running)"
	@echo "  make doctor     Check that Ollama and the models are reachable"
	@echo "  make models     List the chat models Ollama has installed"
	@echo "  make clean      Remove caches and temporary uploads"
	@echo "  make reset      Delete every indexed workspace"

install:
	$(PIP) install -r requirements.txt

install-dev:
	$(PIP) install -r requirements-dev.txt
	$(PYTHON) -m playwright install chromium

run:
	FILO_PORT=$(PORT) $(PYTHON) app.py

dev:
	FILO_PORT=$(PORT) $(PYTHON) app.py

test:
	$(PYTHON) tests/test_security.py

security:
	$(PYTHON) tests/test_security.py

crawl:
	$(PYTHON) tests/crawl_ui.py

structure:
	$(PYTHON) tests/audit_structure.py

layout:
	$(PYTHON) tests/audit_layout.py

inspect:
	$(PYTHON) tests/inspect_layout.py

recrawl:
	$(PYTHON) tests/recrawl.py

documents:
	$(PYTHON) tests/test_documents.py

reading:
	$(PYTHON) tests/test_reading.py

verify: test structure crawl layout recrawl documents reading
	@echo ""
	@echo "All suites passed."

doctor:
	@echo "== Python =="
	@$(PYTHON) --version
	@echo ""
	@echo "== Ollama =="
	@curl -s http://localhost:11434/api/tags | $(PYTHON) -c \
	  "import sys,json; d=json.load(sys.stdin); print('\n'.join('  '+m['name'] for m in d.get('models',[])))" \
	  || echo "  Ollama is not reachable at http://localhost:11434"
	@echo ""
	@echo "== Tesseract (optional OCR) =="
	@command -v tesseract >/dev/null 2>&1 && tesseract --version 2>&1 | head -1 || echo "  not installed (brew install tesseract)"

models:
	@curl -s http://localhost:11434/api/tags | $(PYTHON) -c \
	  "import sys,json; d=json.load(sys.stdin); print('\n'.join(m['name'] for m in d.get('models',[])))"

clean:
	rm -rf __pycache__ .pytest_cache
	rm -rf uploads
	mkdir -p uploads

reset:
	rm -rf workspaces
	mkdir -p workspaces
	@echo "All indexed workspaces deleted."
