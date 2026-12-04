"""
Code-aware chunking with tree-sitter.

Instead of cutting every 500 characters, we parse each file into a syntax tree
and make one chunk per function / class / method. Anything left over at the top
of a file (imports, constants, config) becomes one "module" chunk.
Files tree-sitter can't parse (README, YAML...) fall back to line windows.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from tree_sitter_language_pack import get_parser

from . import config

# file extension -> tree-sitter language name
LANGS = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript",
    ".ts": "typescript", ".tsx": "tsx", ".go": "go", ".java": "java", ".rb": "ruby",
    ".rs": "rust", ".php": "php", ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp",
    ".cc": "cpp", ".cs": "csharp", ".kt": "kotlin", ".swift": "swift", ".scala": "scala",
}

# node types that count as "a unit of code worth its own chunk"
DEF_TYPES = {
    "function_definition", "function_declaration", "function_item", "method_definition",
    "method_declaration", "method", "singleton_method", "constructor_declaration",
    "class_definition", "class_declaration", "class", "class_specifier", "struct_item",
    "impl_item", "trait_item", "enum_item", "interface_declaration", "struct_specifier",
    "module", "type_declaration", "lexical_declaration", "decorated_definition",
    "object_declaration", "protocol_declaration", "arrow_function",
}
# containers we descend into to find methods when they're too big
CONTAINER_TYPES = {
    "class_definition", "class_declaration", "class", "impl_item", "trait_item",
    "class_specifier", "interface_declaration", "object_declaration", "decorated_definition",
}

TEXT_EXTS = {".md", ".rst", ".txt", ".yml", ".yaml", ".toml", ".json", ".cfg", ".ini",
             ".html", ".css", ".scss", ".sql", ".sh", ".dockerfile", ".gradle", ".xml"}
TEXT_NAMES = {"Dockerfile", "Makefile", "Procfile"}
SKIP_DIRS = {".git", "node_modules", "vendor", "dist", "build", "__pycache__", ".venv",
             "venv", "target", ".next", "coverage", ".idea", ".vscode"}


@dataclass
class Chunk:
    path: str           # repo-relative path
    start_line: int     # 1-based, inclusive
    end_line: int
    kind: str           # function / class / module / text
    symbol: str         # e.g. "AuthService.login"
    language: str
    text: str
    meta: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"{self.path}:{self.start_line}-{self.end_line}"

    def embed_text(self) -> str:
        # Prefix with path + symbol so "where is auth handled?" can match
        # a file called auth/middleware.py even if the code never says "auth".
        return f"File: {self.path}\nSymbol: {self.symbol} ({self.kind})\n\n{self.text}"


def _node_name(node, src: bytes) -> str:
    n = node.child_by_field_name("name")
    if n is None:
        # decorated_definition / lexical_declaration: look one level down
        for c in node.children:
            n = c.child_by_field_name("name")
            if n is not None:
                break
    return src[n.start_byte : n.end_byte].decode(errors="replace") if n else "<anonymous>"


def _kind(node_type: str) -> str:
    if "class" in node_type or node_type in {"struct_item", "impl_item", "trait_item",
                                             "interface_declaration", "struct_specifier", "enum_item"}:
        return "class"
    return "function"


def _windows(lines: list[str], start: int, size: int, overlap: int):
    """Yield (start_line, end_line, text) windows; start is 1-based."""
    i = 0
    while i < len(lines):
        part = lines[i : i + size]
        yield start + i, start + i + len(part) - 1, "\n".join(part)
        if i + size >= len(lines):
            break
        i += size - overlap


def _emit(node, src, lines, rel, lang, parent, out, covered):
    s, e = node.start_point[0], node.end_point[0]  # 0-based rows
    name = _node_name(node, src)
    symbol = f"{parent}.{name}" if parent else name
    length = e - s + 1

    if length > config.MAX_CHUNK_LINES and node.type in CONTAINER_TYPES:
        # Big class: emit its header + each method separately
        body = node.child_by_field_name("body") or node
        inner = [c for c in _walk_defs(body)]
        if inner:
            first = inner[0].start_point[0]
            out.append(Chunk(rel, s + 1, first, "class", symbol, lang, "\n".join(lines[s:first])))
            for c in inner:
                _emit(c, src, lines, rel, lang, symbol, out, covered)
            covered.update(range(s, e + 1))
            return

    if length > config.MAX_CHUNK_LINES:
        # Huge function: split into windows but keep the symbol name on each
        for a, b, t in _windows(lines[s : e + 1], s + 1, config.MAX_CHUNK_LINES, 15):
            out.append(Chunk(rel, a, b, _kind(node.type), symbol, lang, t, {"partial": True}))
    else:
        out.append(Chunk(rel, s + 1, e + 1, _kind(node.type), symbol, lang, "\n".join(lines[s : e + 1])))
    covered.update(range(s, e + 1))


def _walk_defs(node):
    """Direct definition children of a node (looking through wrappers like export statements)."""
    for c in node.children:
        if c.type in DEF_TYPES:
            yield c
        elif c.type in {"export_statement", "declaration_list", "class_body", "block", "body_statement"}:
            yield from _walk_defs(c)


def chunk_code(path: Path, rel: str, lang: str) -> list[Chunk]:
    src = path.read_bytes()
    lines = src.decode(errors="replace").splitlines()
    tree = get_parser(lang).parse(src)
    out: list[Chunk] = []
    covered: set[int] = set()
    for node in _walk_defs(tree.root_node):
        _emit(node, src, lines, rel, lang, "", out, covered)

    # Everything not inside a definition = module-level code (imports, constants, main block)
    leftover = [i for i in range(len(lines)) if i not in covered and lines[i].strip()]
    if leftover:
        a, b = leftover[0], leftover[-1]
        text = "\n".join(lines[i] for i in leftover)
        if len(leftover) <= config.MAX_CHUNK_LINES:
            out.append(Chunk(rel, a + 1, b + 1, "module", Path(rel).stem, lang, text))
        else:
            for wa, wb, t in _windows(lines[a : b + 1], a + 1, config.FALLBACK_WINDOW, config.FALLBACK_OVERLAP):
                out.append(Chunk(rel, wa, wb, "module", Path(rel).stem, lang, t))
    return out


def chunk_text(path: Path, rel: str) -> list[Chunk]:
    lines = path.read_text(errors="replace").splitlines()
    return [
        Chunk(rel, a, b, "text", Path(rel).name, "text", t)
        for a, b, t in _windows(lines, 1, config.FALLBACK_WINDOW, config.FALLBACK_OVERLAP)
        if t.strip()
    ]


def iter_files(root: Path):
    for p in sorted(root.rglob("*")):
        if not p.is_file() or any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        if p.stat().st_size > config.MAX_FILE_BYTES:
            continue
        yield p


def chunk_repo(root: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for p in iter_files(root):
        rel = p.relative_to(root).as_posix()
        ext = p.suffix.lower()
        try:
            if ext in LANGS:
                chunks.extend(chunk_code(p, rel, LANGS[ext]))
            elif ext in TEXT_EXTS or p.name in TEXT_NAMES:
                chunks.extend(chunk_text(p, rel))
        except Exception as e:  # noqa: BLE001  one bad file shouldn't stop indexing
            print(f"skip {rel}: {e}")
    return chunks


def file_tree(root: Path, limit: int = 400) -> list[str]:
    """Plain list of repo files, used by the architecture/onboarding extras."""
    return [p.relative_to(root).as_posix() for p in iter_files(root)][:limit]
