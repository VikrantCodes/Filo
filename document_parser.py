"""Uniform document parsing for Filo.

Every supported file type is normalised into a list of ``Page`` records so the
RAG engine can chunk and cite them without caring what the source format was.

Supported:
    text / code  .txt .md .markdown .rst .log .tex .json .yaml .yml .xml
    pdf          .pdf
    word         .docx
    powerpoint   .pptx
    spreadsheet  .xlsx .csv .tsv
    web          .html .htm
    notebooks    .ipynb
    images       .png .jpg .jpeg .bmp .gif .tif .tiff .webp  (OCR via tesseract)
    ebooks       .epub
    by name      Dockerfile Makefile CMakeLists.txt .gitignore .editorconfig

Legacy binary formats (.doc, .ppt, .xls) are NOT supported: they need a
conversion step that this offline tool deliberately does not depend on.
"""

from __future__ import annotations

import html as html_lib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# --------------------------------------------------------------------------- map

TEXT_EXT = {
    ".txt", ".md", ".markdown", ".rst", ".log", ".tex", ".json", ".yaml",
    ".yml", ".xml", ".toml", ".ini", ".cfg", ".conf", ".env", ".srt", ".vtt",
}
CODE_EXT = {
    ".py", ".cpp", ".cc", ".cxx", ".c", ".h", ".hpp", ".java", ".js", ".jsx",
    ".ts", ".tsx", ".go", ".rs", ".rb", ".php", ".swift", ".kt", ".kts", ".m",
    ".mm", ".cs", ".scala", ".sh", ".bash", ".zsh", ".sql", ".r", ".jl", ".lua",
    ".pl", ".vim", ".asm", ".s", ".make", ".cmake", ".gradle", ".css", ".scss",
    ".less", ".vue", ".svelte", ".sql", ".proto", ".tf", ".dart", ".ex", ".erl",
}
WEB_EXT = {".html", ".htm", ".xhtml"}
SHEET_EXT = {".csv", ".tsv"}
WORD_EXT = {".docx"}
PPT_EXT = {".pptx"}
XLSX_EXT = {".xlsx"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}
EBOOK_EXT = {".epub"}
NOTEBOOK_EXT = {".ipynb"}
PDF_EXT = {".pdf"}

# Files identified by their exact basename rather than an extension.
BASENAME_EXT = {
    "dockerfile": ".dockerfile",
    "makefile": ".makefile",
    "gnumakefile": ".makefile",
    "cmakelists.txt": ".cmake",
    "gitignore": ".gitignore",
    "gitattributes": ".gitattributes",
    "editorconfig": ".editorconfig",
    "license": ".license",
    "readme": ".readme",
}

ALL_EXT = (
    TEXT_EXT | CODE_EXT | WEB_EXT | SHEET_EXT | WORD_EXT | PPT_EXT
    | XLSX_EXT | IMAGE_EXT | EBOOK_EXT | NOTEBOOK_EXT | PDF_EXT
    | set(BASENAME_EXT.values())
)

# Friendly grouping used by the UI's document-representation screen.
KIND_BY_EXT: Dict[str, str] = {}
for _e in PDF_EXT:
    KIND_BY_EXT[_e] = "pdf"
for _e in WORD_EXT:
    KIND_BY_EXT[_e] = "word"
for _e in PPT_EXT:
    KIND_BY_EXT[_e] = "slides"
for _e in XLSX_EXT | SHEET_EXT:
    KIND_BY_EXT[_e] = "sheet"
for _e in IMAGE_EXT:
    KIND_BY_EXT[_e] = "image"
for _e in EBOOK_EXT:
    KIND_BY_EXT[_e] = "ebook"
for _e in NOTEBOOK_EXT:
    KIND_BY_EXT[_e] = "notebook"
for _e in WEB_EXT:
    KIND_BY_EXT[_e] = "web"
for _e in CODE_EXT:
    KIND_BY_EXT[_e] = "code"
for _e in TEXT_EXT:
    KIND_BY_EXT[_e] = "text"
# Basename-identified files (Dockerfile, Makefile, .gitignore) are source files.
for _e in BASENAME_EXT.values():
    KIND_BY_EXT[_e] = "code"

KIND_LABELS = {
    "pdf": "PDF document",
    "word": "Word document",
    "slides": "Presentation",
    "sheet": "Spreadsheet",
    "image": "Image (OCR)",
    "ebook": "E-book",
    "notebook": "Jupyter notebook",
    "web": "Web page",
    "code": "Source code",
    "text": "Text document",
}


def extension_of(filename: str) -> str:
    """Resolve the extension used for classification.

    Dotfiles such as ``.gitignore`` and extensionless files such as
    ``Dockerfile`` are recognised by their basename, so the same value is
    used for validation, dispatch and display.
    """
    base = os.path.basename(filename or "").lower()
    # BASENAME_EXT keys may be written with or without a leading dot, and the
    # incoming filename may itself be a dotfile such as ".gitignore".
    stem = base.lstrip(".")
    for key, ext in BASENAME_EXT.items():
        if stem == key.lstrip("."):
            return ext
    ext = os.path.splitext(base)[1].lower()
    if ext in ALL_EXT:
        return ext
    # A dotfile with no extension of its own (e.g. ".env") is still a known
    # extension when prefixed with a dot.
    if base.startswith(".") and base in ALL_EXT:
        return base
    return ext


def file_kind(filename: str) -> str:
    ext = extension_of(filename)
    return KIND_BY_EXT.get(ext, "text")


def kind_label(filename: str) -> str:
    return KIND_LABELS.get(file_kind(filename), "Document")


@dataclass
class Page:
    """One logical page / section / slide of a parsed document."""

    number: int
    text: str
    label: str = ""          # e.g. "Page 3", "Slide 2", "Sheet: Scores"
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"number": self.number, "label": self.label, "text": self.text, "meta": self.meta}


@dataclass
class ParsedDocument:
    pages: List[Page]
    kind: str
    label: str
    warnings: List[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    @property
    def page_count(self) -> int:
        return len(self.pages)


# --------------------------------------------------------------------------- utils

def _clean(text: str) -> str:
    """Tidy text while preserving line structure and indentation.

    Collapsing every run of spaces would destroy the indentation of a code
    block, so the leading whitespace on each line is left alone and only the
    interior runs are squeezed.
    """
    text = text.replace("\x00", " ")
    lines = []
    for line in text.splitlines():
        stripped = line.lstrip(" \t")
        indent = line[: len(line) - len(stripped)]
        body = re.sub(r"[ \t]+", " ", stripped).rstrip()
        lines.append(indent + body)
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _read_text(path: str) -> str:
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            with open(path, "r", encoding=encoding) as fh:
                return fh.read()
        except (UnicodeDecodeError, OSError):
            continue
    with open(path, "r", encoding="utf-8", errors="ignore") as fh:
        return fh.read()


def _tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


# --------------------------------------------------------------------------- parsers

def _parse_pdf(path: str) -> ParsedDocument:
    warnings: List[str] = []
    pages: List[Page] = []
    doc = None
    try:
        import pymupdf  # type: ignore

        doc = pymupdf.open(path)
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text") or ""
            if not text.strip() and _tesseract_available():
                text = _ocr_pdf_page(doc, i, warnings)
            pages.append(Page(number=i, text=_clean(text), label=f"Page {i}"))
    except Exception:
        from pypdf import PdfReader

        reader = PdfReader(path)
        try:
            for i, page in enumerate(reader.pages, start=1):
                try:
                    text = page.extract_text() or ""
                except Exception:
                    text = ""
                pages.append(Page(number=i, text=_clean(text), label=f"Page {i}"))
        finally:
            # Release the file handle even if extraction raised.
            try:
                reader.close()
            except Exception:  # noqa: BLE001
                pass
    finally:
        # Always release the file handle, even if OCR or extraction raised.
        if doc is not None:
            try:
                doc.close()
            except Exception:  # noqa: BLE001
                pass

    return ParsedDocument(
        pages=pages, kind="pdf", label="PDF document",
        warnings=warnings,
        meta={"pages": len(pages)},
    )


def _ocr_pdf_page(doc, page_index: int, warnings: List[str]) -> str:
    """Rasterise a PDF page and OCR it with tesseract."""
    tmp_path = None
    try:
        page = doc[page_index - 1]
        pix = page.get_pixmap(dpi=200)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = tmp.name
        pix.save(tmp_path)
        text = _ocr_image_file(tmp_path)
        if text.strip():
            warnings.append(f"Page {page_index} was OCR'd (no embedded text layer).")
        return text
    except Exception:
        return ""
    finally:
        # The temporary raster must never be left behind.
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _ocr_image_file(path: str) -> str:
    if not _tesseract_available():
        return ""
    # macOS sandboxes child processes against symlinked paths such as /tmp,
    # so hand tesseract the fully resolved path.
    try:
        path = os.path.realpath(path)
    except OSError:
        pass
    try:
        result = subprocess.run(
            ["tesseract", path, "stdout", "--psm", "3"],
            capture_output=True, text=True, errors="replace", timeout=180,
        )
        if result.returncode != 0:
            return ""
        return result.stdout or ""
    except (subprocess.SubprocessError, OSError):
        return ""


def _parse_image(path: str) -> ParsedDocument:
    warnings: List[str] = []
    text = ""
    if _tesseract_available():
        text = _ocr_image_file(path)
    else:
        warnings.append(
            "tesseract is not installed, so this image could not be read. "
            "Install it with: brew install tesseract"
        )

    width = height = None
    try:
        from PIL import Image

        with Image.open(path) as img:
            width, height = img.size
    except Exception:
        pass

    meta = {"ocr": bool(text.strip())}
    if width:
        meta["dimensions"] = f"{width}x{height}"

    return ParsedDocument(
        pages=[Page(number=1, text=_clean(text), label="Image 1", meta=meta)],
        kind="image", label="Image (OCR)",
        warnings=warnings,
        meta=meta,
    )


def _parse_docx(path: str) -> ParsedDocument:
    try:
        import docx  # type: ignore

        document = docx.Document(path)
        paragraphs = [p.text for p in document.paragraphs]
        body = _clean("\n".join(paragraphs))

        tables: List[str] = []
        for t_index, table in enumerate(document.tables, start=1):
            rows = []
            for row in table.rows:
                rows.append(" | ".join(cell.text.strip() for cell in row.cells))
            tables.append(f"Table {t_index}:\n" + "\n".join(rows))

        full = body + ("\n\n" + "\n\n".join(tables) if tables else "")
        return ParsedDocument(
            pages=[Page(number=1, text=_clean(full), label="Document")],
            kind="word", label="Word document",
            meta={"tables": len(document.tables), "paragraphs": len(paragraphs)},
        )
    except Exception:
        # Fall back to raw XML text extraction from the zip container.
        return _parse_ooxml_text(path, "word", "Word document")


def _parse_pptx(path: str) -> ParsedDocument:
    try:
        from pptx import Presentation  # type: ignore

        prs = Presentation(path)
        pages: List[Page] = []
        for i, slide in enumerate(prs.slides, start=1):
            chunks: List[str] = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    text = "\n".join(p.text for p in shape.text_frame.paragraphs)
                    if text.strip():
                        chunks.append(text)
                if getattr(shape, "has_table", False):
                    for row in shape.table.rows:
                        chunks.append(" | ".join(c.text.strip() for c in row.cells))
            pages.append(Page(number=i, text=_clean("\n".join(chunks)), label=f"Slide {i}"))
        return ParsedDocument(
            pages=pages, kind="slides", label="Presentation",
            meta={"slides": len(pages)},
        )
    except Exception:
        return _parse_ooxml_text(path, "slides", "Presentation")


def _parse_ooxml_text(path: str, kind: str, label: str) -> ParsedDocument:
    """Grab all <w:t> / <a:t> runs out of a docx/pptx container."""
    chunks: List[str] = []
    try:
        with zipfile.ZipFile(path) as zf:
            names = sorted(
                n for n in zf.namelist()
                if n.endswith(".xml") and ("document" in n or "slide" in n or "notes" in n)
            )
            for name in names:
                raw = zf.read(name).decode("utf-8", errors="ignore")
                texts = re.findall(r"<(?:w|a):t[^>]*>(.*?)</(?:w|a):t>", raw, re.S)
                joined = " ".join(html_lib.unescape(t) for t in texts).strip()
                if joined:
                    chunks.append(joined)
    except Exception:
        pass
    return ParsedDocument(
        pages=[Page(number=1, text=_clean("\n\n".join(chunks)), label=label)],
        kind=kind, label=label,
    )


def _parse_xlsx(path: str) -> ParsedDocument:
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        pages: List[Page] = []
        try:
            for ws in wb.worksheets:
                rows: List[str] = []
                for row in ws.iter_rows(values_only=True):
                    cells = ["" if c is None else str(c) for c in row]
                    if any(c.strip() for c in cells):
                        rows.append(" | ".join(cells))
                pages.append(
                    Page(number=len(pages) + 1, text=_clean("\n".join(rows)),
                         label=f"Sheet: {ws.title}")
                )
        finally:
            # Close the workbook even if a sheet failed to read.
            try:
                wb.close()
            except Exception:  # noqa: BLE001
                pass
        return ParsedDocument(
            pages=pages, kind="sheet", label="Spreadsheet",
            meta={"sheets": len(pages)},
        )
    except Exception:
        return _parse_ooxml_text(path, "sheet", "Spreadsheet")


def _parse_csv(path: str) -> ParsedDocument:
    ext = os.path.splitext(path)[1].lower()
    sep = "\t" if ext == ".tsv" else ","
    try:
        import pandas as pd

        frame = pd.read_csv(path, sep=sep, dtype=str, keep_default_na=False)
        pages: List[Page] = []
        chunk_rows = 200
        for start in range(0, max(len(frame), 1), chunk_rows):
            block = frame.iloc[start:start + chunk_rows]
            header = " | ".join(str(c) for c in frame.columns)
            rows = [" | ".join(str(v) for v in row) for row in block.values.tolist()]
            pages.append(
                Page(number=len(pages) + 1,
                     text=_clean(f"Columns: {header}\n" + "\n".join(rows)),
                     label=f"Rows {start + 1}-{min(start + chunk_rows, len(frame))}")
            )
        return ParsedDocument(
            pages=pages, kind="sheet", label="Spreadsheet",
            meta={"rows": len(frame), "columns": len(frame.columns)},
        )
    except Exception:
        raw = _read_text(path)
        lines = [ln for ln in raw.splitlines() if ln.strip()]
        pages: List[Page] = []
        chunk_rows = 200
        for start in range(0, max(len(lines), 1), chunk_rows):
            pages.append(
                Page(number=len(pages) + 1,
                     text=_clean("\n".join(lines[start:start + chunk_rows])),
                     label=f"Rows {start + 1}-{min(start + chunk_rows, len(lines))}")
            )
        return ParsedDocument(
            pages=pages, kind="sheet", label="Spreadsheet",
            meta={"rows": len(lines)},
        )


def _parse_html(path: str) -> ParsedDocument:
    raw = _read_text(path)
    try:
        from bs4 import BeautifulSoup  # type: ignore

        soup = BeautifulSoup(raw, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        title = soup.title.get_text(strip=True) if soup.title else ""
        main = soup.body or soup
        text = _clean(main.get_text("\n"))
        return ParsedDocument(
            pages=[Page(number=1, text=text, label="Page 1", meta={"title": title})],
            kind="web", label="Web page", meta={"title": title},
        )
    except Exception:
        stripped = re.sub(r"<[^>]+>", " ", raw)
        return ParsedDocument(
            pages=[Page(number=1, text=_clean(stripped), label="Page 1")],
            kind="web", label="Web page",
        )


def _parse_ipynb(path: str) -> ParsedDocument:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            nb = json.load(fh)
        chunks: List[str] = []
        for cell in nb.get("cells", []):
            source = "".join(cell.get("source", []))
            outputs: List[str] = []
            for out in cell.get("outputs", []):
                text = out.get("text") or []
                if isinstance(text, list):
                    outputs.append("".join(text))
                elif out.get("data", {}).get("text/plain"):
                    outputs.append("".join(out["data"]["text/plain"]))
            if source.strip():
                chunks.append(source)
            if outputs:
                chunks.append("Output:\n" + "\n".join(o for o in outputs if o))
        return ParsedDocument(
            pages=[Page(number=1, text=_clean("\n\n".join(chunks)), label="Notebook")],
            kind="notebook", label="Jupyter notebook",
            meta={"cells": len(nb.get("cells", []))},
        )
    except Exception:
        return ParsedDocument(
            pages=[Page(number=1, text=_clean(_read_text(path)), label="Notebook")],
            kind="notebook", label="Jupyter notebook",
        )


def _parse_epub(path: str) -> ParsedDocument:
    try:
        from bs4 import BeautifulSoup  # type: ignore

        pages: List[Page] = []
        with zipfile.ZipFile(path) as zf:
            names = sorted(
                (n for n in zf.namelist() if n.lower().endswith((".xhtml", ".html", ".htm"))),
                key=lambda n: (len(n), n),
            )
            for name in names:
                try:
                    soup = BeautifulSoup(zf.read(name).decode("utf-8", errors="ignore"),
                                         "html.parser")
                    for tag in soup(["script", "style"]):
                        tag.decompose()
                    text = _clean(soup.get_text("\n"))
                except Exception:
                    continue
                if text:
                    pages.append(Page(number=len(pages) + 1, text=text, label=f"Section {len(pages) + 1}"))
        return ParsedDocument(
            pages=pages, kind="ebook", label="E-book", meta={"sections": len(pages)},
        )
    except Exception as exc:
        # A corrupt EPUB must be reported as invalid rather than indexed as
        # arbitrary binary text.
        raise ValueError(f"This .epub file could not be read: {exc}") from exc


def _parse_code(path: str, filename: str) -> ParsedDocument:
    raw = _read_text(path)
    lines = raw.splitlines()
    language = _guess_language(filename)
    header = f"Source file: {filename} ({language})" if language else f"Source file: {filename}"
    return ParsedDocument(
        pages=[Page(number=1, text=_clean(header + "\n" + raw), label="Source")],
        kind="code", label="Source code",
        meta={"language": language, "lines": len(lines)},
    )


def _guess_language(filename: str) -> str:
    ext = extension_of(filename)
    mapping = {
        ".py": "Python", ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".c": "C",
        ".h": "C/C++ header", ".hpp": "C++ header", ".java": "Java", ".js": "JavaScript",
        ".jsx": "JavaScript (JSX)", ".ts": "TypeScript", ".tsx": "TypeScript (TSX)",
        ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".php": "PHP", ".swift": "Swift",
        ".kt": "Kotlin", ".cs": "C#", ".scala": "Scala", ".sh": "Shell",
        ".sql": "SQL", ".r": "R", ".jl": "Julia", ".lua": "Lua", ".pl": "Perl",
        ".html": "HTML", ".css": "CSS", ".scss": "SCSS", ".less": "Less",
        ".vue": "Vue", ".svelte": "Svelte", ".dart": "Dart", ".ex": "Elixir",
        ".dockerfile": "Dockerfile", ".makefile": "Makefile",
    }
    return mapping.get(ext, "")


def _split_by_headings(text: str) -> List[Tuple[str, str]]:
    """Split Markdown-ish text into (label, body) sections on headings.

    A heading starts a new section; the text before the first heading becomes
    a preamble section. This is what makes a lecture-notes file navigable by
    page in the reader instead of one unreadable wall of text.
    """
    lines = text.split("\n")
    sections: List[Tuple[str, List[str]]] = []
    current_label = ""
    current: List[str] = []

    for line in lines:
        match = re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
        if match:
            if current and any(part.strip() for part in current):
                sections.append((current_label, current))
            current_label = match.group(2).strip()
            current = [line]
        else:
            current.append(line)

    if current and any(part.strip() for part in current):
        sections.append((current_label, current))

    return [(label, "\n".join(body)) for label, body in sections]


def _parse_text(path: str) -> ParsedDocument:
    raw = _clean(_read_text(path))
    sections = _split_by_headings(raw)

    # Without headings, fall back to blank-line groups so a long plain-text
    # file still gets more than one page.
    if len(sections) <= 1:
        blocks = [block for block in re.split(r"\n\s*\n", raw) if block.strip()]
        if len(blocks) > 1:
            sections = [("", block) for block in blocks]

    if not sections:
        sections = [("", raw)]

    pages: List[Page] = []
    for index, (label, body) in enumerate(sections, start=1):
        cleaned = _clean(body)
        if not cleaned:
            continue
        if label:
            display = label if len(label) <= 70 else label[:67] + "…"
        else:
            display = f"Section {index}"
        pages.append(Page(number=len(pages) + 1, text=cleaned, label=display))

    if not pages:
        pages = [Page(number=1, text=raw, label="Document")]

    return ParsedDocument(
        pages=pages, kind="text", label="Text document",
        meta={"sections": len(pages)},
    )


# --------------------------------------------------------------------------- entry

def parse_file(path: str, filename: Optional[str] = None) -> ParsedDocument:
    """Parse any supported file into a normalised ParsedDocument.

    Dispatch uses the same ``extension_of`` classification used by the upload
    endpoint and the UI, so a file can never be labelled one way and parsed
    another.
    """
    filename = filename or os.path.basename(path)
    ext = extension_of(filename)

    if ext in PDF_EXT:
        return _parse_pdf(path)
    if ext in IMAGE_EXT:
        return _parse_image(path)
    if ext in WORD_EXT:
        return _parse_docx(path)
    if ext in PPT_EXT:
        return _parse_pptx(path)
    if ext in XLSX_EXT:
        return _parse_xlsx(path)
    if ext in SHEET_EXT:
        return _parse_csv(path)
    if ext in WEB_EXT:
        return _parse_html(path)
    if ext in NOTEBOOK_EXT:
        return _parse_ipynb(path)
    if ext in EBOOK_EXT:
        return _parse_epub(path)
    if ext in CODE_EXT or ext in BASENAME_EXT.values():
        return _parse_code(path, filename)
    return _parse_text(path)


def supported_extensions() -> List[str]:
    return sorted(ALL_EXT)


def accept_attribute() -> str:
    return ",".join(supported_extensions())
