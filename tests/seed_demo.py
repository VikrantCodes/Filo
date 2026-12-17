"""Seed Filo with realistic demo workspaces.

Used by the README screenshot capture. Creates three subjects with a mix of
formats (markdown, PDF, Python source, CSV) so the hub, the document
representation screen and the chat all have something true to show.

Run with the server already listening:  python3.11 tests/seed_demo.py
"""

from __future__ import annotations

import io
import os
import sys
import time

import requests

BASE = os.environ.get("FILO_TEST_BASE", "http://127.0.0.1:5000")

COMPILER_MD = """# Compiler Design — Module 1: Lexical Analysis

## 1.1 The role of the lexer

The lexical analyser is the first phase of a compiler. It converts a raw
character stream into a sequence of tokens, which are then handed to the
parser. The lexer is the only phase that works directly with characters; every
later phase works with tokens.

A token is a tuple of a token type and its lexeme. For example, in the
statement `int total = 42;` the lexer emits the keyword `int`, the identifier
`total`, the assignment operator `=`, the integer literal `42`, and the
end-of-statement marker.

## 1.2 Regular expressions

Most lexical rules are regular, so they can be written as regular expressions.
A maximal munch rule is applied: whenever two rules match at the same
position, the longer match wins. If two rules match the same length, the
earlier rule in the specification wins.

The classic ambiguity is the pair of rules that recognise the relational
operators `<`, `<=`, `>`, `>=`. Without maximal munch the input `a <= b`
would be split into `<`, `=`, `b`.

## 1.3 The transition table

A deterministic finite automaton is usually implemented as a transition table.
Each row is a state and each column is a symbol. The table is compressed by
merging equivalent states, which gives a minimal DFA.

## Module 2: Syntax Analysis

A parser checks whether the token sequence is grammatically valid and builds
a parse tree. Context-free grammars are the standard notation: productions
such as `E -> E + T | T` describe expression syntax.

Top-down parsing uses left recursion elimination and left factoring. Bottom-up
parsing uses shift-reduce techniques with LR(1) item sets, which are the most
powerful practical parsers.
"""

LEXER_PY = '''"""A hand-written lexical analyser for the Dragon book grammar."""

from dataclasses import dataclass

KEYWORDS = {"int", "float", "if", "else", "while", "return", "void"}
SINGLE = {"+": "PLUS", "-": "MINUS", "*": "MULT", "/": "DIV", "=": "ASSIGN",
          "<": "LT", ">": "GT", "(": "LPAREN", ")": "RPAREN",
          "{": "LBRACE", "}": "RBRACE", ";": "SEMI", ",": "COMMA"}


@dataclass
class Token:
    kind: str
    lexeme: str
    line: int

    def __repr__(self) -> str:
        return f"Token({self.kind!r}, {self.lexeme!r}, line={self.line})"


def scan(source: str) -> list[Token]:
    """Turn a source string into a list of tokens."""
    tokens: list[Token] = []
    i = 0
    line = 1
    while i < len(source):
        ch = source[i]
        if ch == "\\n":
            line += 1
            i += 1
            continue
        if ch.isspace():
            i += 1
            continue
        if ch.isalpha() or ch == "_":
            start = i
            while i < len(source) and (source[i].isalnum() or source[i] == "_"):
                i += 1
            word = source[start:i]
            kind = "KEYWORD" if word in KEYWORDS else "ID"
            tokens.append(Token(kind, word, line))
            continue
        if ch.isdigit():
            start = i
            while i < len(source) and (source[i].isdigit() or source[i] == "."):
                i += 1
            tokens.append(Token("NUMBER", source[start:i], line))
            continue
        if ch in SINGLE:
            tokens.append(Token(SINGLE[ch], ch, line))
            i += 1
            continue
        raise SyntaxError(f"unexpected character {ch!r} on line {line}")
    tokens.append(Token("EOF", "", line))
    return tokens
'''

OS_CSV = """module,concept,metric,value,notes
Scheduler,Round Robin,context switch cost,120 us,measured on 4-core VM
Scheduler,Priority,starvation risk,high,no ageing by default
Memory,Page Table,TLB reach,4 KB,per page
Memory,Demand Paging,major fault cost,8 ms,disk backed
File System,Ext4,directory index,HTree,large directories
File System,Inode,metadata size,256 B,per file
Synchronisation,Mutex,uncontended lock,20 ns,pthread benchmark
Synchronisation,Spinlock,contended lock,1.4 us,under contention
Deadlock,Banker's Algorithm,safe state check,O(n*m),matrix scan
"""

DB_CSV = """roll,subject,document,chunks,score
2019,Compiler Design,compiler-notes.md,18,0.61
2020,Compiler Design,lexer.py,9,0.58
2021,Compiler Design,dfa-transitions.png,4,0.55
2019,Operating Systems,scheduling.csv,7,0.63
2020,Operating Systems,module-2-memory.pdf,22,0.60
"""


def _pdf_bytes(title: str, lines: list[str]) -> bytes:
    """Build a small multi-page PDF with pymupdf."""
    import fitz

    doc = fitz.open()
    for page_no in range(2):
        page = doc.new_page()
        y = 72
        if page_no == 0:
            page.insert_text((72, y), title, fontsize=18, fontname="hebo")
            y += 36
        for line in lines:
            page.insert_text((72, y), line, fontsize=11, fontname="helv")
            y += 18
            if y > 760:
                break
    data = doc.tobytes()
    doc.close()
    return data


def upload(slug: str, name: str, content: bytes, mime: str) -> bool:
    r = requests.post(
        f"{BASE}/api/upload",
        files={"file": (name, content, mime)},
        data={"slug": slug},
        timeout=60,
    )
    if r.status_code != 201:
        print(f"  upload failed {name}: {r.status_code} {r.text[:200]}")
        return False
    uid = r.json()["upload_id"]
    ir = requests.post(f"{BASE}/api/index/{slug}", json={"upload_id": uid}, timeout=60)
    if ir.status_code != 200:
        print(f"  index failed {name}: {ir.status_code} {ir.text[:200]}")
        return False
    return True


def wait(slug: str, timeout: float = 90) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            st = requests.get(f"{BASE}/api/index-status/{slug}", timeout=10).json()
        except requests.RequestException:
            time.sleep(0.5)
            continue
        if st.get("status") in ("done", "error"):
            if st.get("status") == "error":
                print(f"  indexing error for {slug}: {st.get('error')}")
            return st.get("status") == "done"
        time.sleep(0.4)
    return False


def make_workspace(subject: str, abbr: str) -> str:
    r = requests.post(
        f"{BASE}/api/workspaces",
        json={"subject_name": subject, "abbreviation": abbr},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["slug"]


def main() -> int:
    print("Seeding demo workspaces…")

    slug = make_workspace("Compiler Design", "CD")
    upload(slug, "compiler-notes.md", COMPILER_MD.encode(), "text/markdown")
    upload(slug, "lexer.py", LEXER_PY.encode(), "text/x-python")
    cd_pdf = _pdf_bytes("Compiler Design — Lecture 3: Parsers", [
        "A parser checks that a token sequence is grammatically valid.",
        "Context-free grammars use productions such as E -> E + T | T.",
        "Top-down parsing needs left recursion eliminated and left factoring.",
        "Bottom-up parsing uses LR(1) item sets and shift-reduce actions.",
        "The LR parser maintains a stack of states and a lookahead token.",
        "A reduce action pops states until a handle is found on the stack.",
        "Conflict is when two actions are possible for the same state and token.",
        "Shift-reduce conflict is resolved in favour of shift by default.",
        "Yacc and Bison generate LALR parsers from a grammar specification.",
        "Abstract syntax trees discard the punctuation of the concrete tree.",
        "The tree is then walked to produce intermediate code or an AST.",
        "Semantic analysis attaches type information to the syntax tree.",
    ])
    upload(slug, "lecture-3-parsers.pdf", cd_pdf, "application/pdf")
    wait(slug)
    print(f"  {slug}: Compiler Design")

    slug2 = make_workspace("Operating Systems", "OS")
    upload(slug2, "scheduling.csv", OS_CSV.encode(), "text/csv")
    pdf = _pdf_bytes("Operating Systems — Module 2: Memory Management", [
        "Virtual memory lets a process address more memory than it physically owns.",
        "A page is the fixed-size unit of physical memory, typically 4 KB.",
        "The page table maps virtual page numbers to physical frame numbers.",
        "The TLB caches recent translations so most references skip the page table.",
        "A page fault is raised when the page is not resident in physical memory.",
        "Demand paging loads a page only when it is first touched.",
        "Replacement policies choose a victim frame: FIFO, LRU or optimal.",
        "Belady's anomaly shows FIFO can fault more pages than LRU under load.",
    ])
    upload(slug2, "module-2-memory.pdf", pdf, "application/pdf")
    wait(slug2)
    print(f"  {slug2}: Operating Systems")

    slug3 = make_workspace("Database Systems", "DB")
    upload(slug3, "index-results.csv", DB_CSV.encode(), "text/csv")
    wait(slug3)
    print(f"  {slug3}: Database Systems")

    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
