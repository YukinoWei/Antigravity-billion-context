"""Zero-dependency 21+ language symbol outliners & signatures-only skeleton engine.

Ported from INK-Q/agy-fast v0.4.1 (`src/tools/outliners/*`) into pure Python 3.12 stdlib:
  - TypeScript / JavaScript (.ts/.tsx/.mts/.cts/.js/.jsx/.mjs/.cjs) incl. Express/Fastify routes & test blocks
  - HTML / Vue SFC / Svelte SFC / Astro / CSS / SCSS / Less / PostCSS
  - Python (.py/.pyi) incl. Flask/FastAPI routes, @dataclass, @pytest.fixture decorator metadata
  - Godot GDScript (.gd)
  - Go (.go) & Rust (.rs)
  - C-like: Java, Kotlin, C#, Swift, C, C++ (multi-line return types, template specializations, C++20 requires), Dart
  - Objective-C / Objective-C++ (.m/.mm & ObjC .h headers with generic categories, @implementation/@protocol)
  - Lua (.lua with per-frame await_do, repeat/until, capped long-bracket scanning)
  - Makefile (Makefile/GNUmakefile/Makefile.*/*.mk/*.mak with :: rules, ::= assigns, define macros)
  - Shell (.sh/.bash/.zsh)
  - Markdown (.md/.mdx)
  - JSON & YAML (.json/.yaml/.yml)
  - SQL (.sql)
  - DevOps & Schema: Dockerfile/Containerfile, Protobuf (.proto), GraphQL (.graphql/.gql), Terraform/HCL (.tf/.tfvars/.hcl)
  - Signatures-only `mode="skeleton"` with imports, types, class members & budget packing
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.agy_utils import utf8_len


@dataclass
class SymbolEntry:
    kind: str
    name: str
    start_line: int
    end_line: int
    depth: int = 0
    detail: str = ""


def format_symbol_line(s: SymbolEntry) -> str:
    indent = "  " * max(0, s.depth)
    span = f"L{s.start_line}-L{s.end_line}" if s.end_line > s.start_line else f"L{s.start_line}"
    detail = f" {s.detail}" if s.detail else ""
    return f"{indent}{span} [{s.kind}] {s.name}{detail}"


# ---------------------------------------------------------------------------
# Brace-balanced scanner (brace-scanner.ts parity)
# ---------------------------------------------------------------------------

def _scan_brace_deltas(lines: list[str], lang: str = "js") -> list[tuple[int, int, int]]:
    """Return per-line (open_count, close_count, end_depth) ignoring strings and comments."""
    in_block_comment = False
    in_backtick = False
    depth = 0
    out: list[tuple[int, int, int]] = []

    for line in lines:
        opens = 0
        closes = 0
        i = 0
        n = len(line)
        in_str: str | None = None
        while i < n:
            ch = line[i]
            nxt = line[i + 1] if i + 1 < n else ""
            if in_block_comment:
                if ch == "*" and nxt == "/":
                    in_block_comment = False
                    i += 2
                    continue
                i += 1
                continue
            if in_backtick:
                if ch == "\\" and lang != "go":
                    i += 2
                    continue
                if ch == "`":
                    in_backtick = False
                i += 1
                continue
            if in_str:
                if ch == "\\":
                    i += 2
                    continue
                if ch == in_str:
                    in_str = None
                i += 1
                continue
            if lang == "shell" and ch == "#":
                break
            if lang != "shell" and ch == "/" and nxt == "/":
                break
            if lang != "shell" and ch == "/" and nxt == "*":
                in_block_comment = True
                i += 2
                continue
            if ch in ('"', "'"):
                if lang == "rust" and ch == "'":
                    # Rust lifetime `'a` vs char literal `'x'`
                    if i + 2 < n and line[i + 2] == "'":
                        i += 3
                        continue
                    if i + 3 < n and line[i + 1] == "\\" and line[i + 3] == "'":
                        i += 4
                        continue
                    i += 1
                    continue
                in_str = ch
                i += 1
                continue
            if ch == "`" and lang in ("js", "go"):
                in_backtick = True
                i += 1
                continue
            if ch == "{":
                opens += 1
                depth += 1
            elif ch == "}":
                closes += 1
                depth = max(0, depth - 1)
            i += 1
        out.append((opens, closes, depth))
    return out


def _find_brace_end(lines: list[str], deltas: list[tuple[int, int, int]], start_idx: int) -> int:
    """Given 0-based start_idx of a brace-delimited construct, return 1-based end line."""
    n = len(lines)
    base_depth = deltas[start_idx - 1][2] if start_idx > 0 else 0
    found_open = False
    for idx in range(start_idx, min(n, start_idx + 25)):
        opens, _, end_d = deltas[idx]
        if opens > 0:
            found_open = True
            if end_d <= base_depth:
                return idx + 1
            for j in range(idx + 1, n):
                if deltas[j][2] <= base_depth:
                    return j + 1
            return n
        # Stop scanning for `{` if we hit a statement terminator on a declaration without body
        stripped = lines[idx].strip()
        if idx > start_idx and stripped.endswith(";") and not stripped.endswith(","):
            return idx + 1
    return start_idx + 1 if not found_open else n


def _find_indent_end(lines: list[str], start_idx: int) -> int:
    """Find end line (1-based) of an indentation-scoped block (Python / GDScript / YAML)."""
    n = len(lines)
    line0 = lines[start_idx]
    base_indent = len(line0) - len(line0.lstrip(" \t"))
    last_non_empty = start_idx
    for idx in range(start_idx + 1, n):
        raw = lines[idx]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        cur_indent = len(raw) - len(raw.lstrip(" \t"))
        if cur_indent <= base_indent:
            break
        last_non_empty = idx
    return last_non_empty + 1


# ---------------------------------------------------------------------------
# Language-specific extractors
# ---------------------------------------------------------------------------

_TS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("class", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:declare\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)")),
    ("interface", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:declare\s+)?interface\s+([A-Za-z_$][\w$]*)")),
    ("type", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:declare\s+)?type\s+([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*=")),
    ("enum", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:declare\s+)?(?:const\s+)?enum\s+([A-Za-z_$][\w$]*)")),
    ("namespace", re.compile(r"^\s*(?:export\s+)?(?:declare\s+)?namespace\s+([A-Za-z_$][\w$.]*)")),
    ("function", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:declare\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)")),
    ("const", re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>")),
    ("const", re.compile(r"^\s*export\s+(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=")),
]
_TS_METHOD_RE = re.compile(
    r"^\s+(?:(?:public|private|protected|static|readonly|override|abstract|async|get|set)\s+)*\*?(constructor|[A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\([^)]*\)\s*(?::[^{;]+)?\s*\{"
)
_TS_CTRL_KW = frozenset({"if", "for", "while", "switch", "catch", "with", "return", "else", "try", "do", "new"})
_TS_ROUTE_RE = re.compile(
    r"^\s*(?:app|router|server|fastify|api)\.(get|post|put|patch|delete|head|options|all|use|route)\s*\(\s*['\"`]([^'\"`]+)['\"`]",
    re.I,
)
_TS_TEST_RE = re.compile(
    r"^\s*(describe|it|test|suite|beforeEach|afterEach|beforeAll|afterAll)(?:\.(?:only|skip|todo))?\s*\(\s*['\"`]([^'\"`]{1,80})['\"`]"
)


def extract_ts_js_symbols(lines: list[str], line_offset: int = 0) -> list[SymbolEntry]:
    deltas = _scan_brace_deltas(lines, "js")
    symbols: list[SymbolEntry] = []
    container_stack: list[tuple[str, int]] = []  # (name, end_line_1based)

    for idx, line in enumerate(lines):
        ln = idx + 1
        while container_stack and ln > container_stack[-1][1]:
            container_stack.pop()
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "/*", "*")):
            continue
        cur_depth = deltas[idx - 1][2] if idx > 0 else 0

        # Express / Fastify route
        m_rt = _TS_ROUTE_RE.match(line)
        if m_rt:
            end_ln = _find_brace_end(lines, deltas, idx)
            symbols.append(
                SymbolEntry("route", f"{m_rt.group(1).upper()} {m_rt.group(2)}", ln + line_offset, end_ln + line_offset, len(container_stack))
            )
            continue

        # Test blocks (describe / it / test)
        m_tst = _TS_TEST_RE.match(line)
        if m_tst:
            end_ln = _find_brace_end(lines, deltas, idx)
            kind = "suite" if m_tst.group(1) in ("describe", "suite") else "test"
            symbols.append(
                SymbolEntry(kind, m_tst.group(2), ln + line_offset, end_ln + line_offset, len(container_stack))
            )
            if kind == "suite" and end_ln > ln:
                container_stack.append((m_tst.group(2), end_ln))
            continue

        matched = False
        for kind, pat in _TS_PATTERNS:
            m = pat.match(line)
            if m:
                name = m.group(1)
                if cur_depth > 0 and kind == "const" and not stripped.startswith("export "):
                    continue
                end_ln = _find_brace_end(lines, deltas, idx) if ("{" in line or kind in ("class", "interface", "enum", "namespace", "function")) else ln
                sym_depth = len(container_stack)
                symbols.append(SymbolEntry(kind, name, ln + line_offset, end_ln + line_offset, sym_depth))
                if kind in ("class", "interface", "namespace") and end_ln > ln:
                    container_stack.append((name, end_ln))
                matched = True
                break
        if matched:
            continue

        # Class method
        if container_stack:
            m_meth = _TS_METHOD_RE.match(line)
            if m_meth and m_meth.group(1) not in _TS_CTRL_KW:
                end_ln = _find_brace_end(lines, deltas, idx)
                symbols.append(SymbolEntry("method", m_meth.group(1), ln + line_offset, end_ln + line_offset, len(container_stack)))

    return symbols


def _extract_python_decorator_detail(decorators: list[str]) -> str:
    """Surface Flask/FastAPI routes, @dataclass, @pytest.fixture metadata (agy-fast #106 parity)."""
    tags: list[str] = []
    for raw in decorators:
        d = raw.strip()
        if re.match(r"^@(?:dataclasses\.)?dataclass\b", d):
            tags.append("@dataclass")
            continue
        if re.match(r"^@pytest\.fixture\b", d):
            tags.append("@pytest.fixture")
            continue
        m_rt = re.match(
            r"^@([A-Za-z_][\w.]*)\.(route|get|post|put|patch|delete|head|options|websocket)\s*\(\s*(?:['\"]([^'\"]+)['\"])?",
            d,
            re.I,
        )
        if m_rt:
            recv = m_rt.group(1).split(".")[-1].lower()
            if recv not in ("os", "sys", "re", "json", "math", "time", "path", "dict", "list", "set", "self", "cls"):
                verb = m_rt.group(2).upper()
                route_path = m_rt.group(3) or ""
                tags.append(f"[{verb} {route_path}]".strip() if route_path else f"[@{m_rt.group(1)}.{m_rt.group(2)}]")
                continue
        if d in ("@staticmethod", "@classmethod", "@property"):
            tags.append(d)
    return " ".join(tags)


def extract_python_symbols(lines: list[str]) -> list[SymbolEntry]:
    """Use Python's built-in AST when valid (100% accurate spans + decorators), falling back to lexical scanner."""
    source = "\n".join(lines)
    try:
        tree = ast.parse(source)
        symbols: list[SymbolEntry] = []

        def _visit(body: list[ast.stmt], depth: int) -> None:
            for node in body:
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    dec_lines = [
                        lines[d.lineno - 1] for d in node.decorator_list
                        if 1 <= d.lineno <= len(lines)
                    ]
                    detail = _extract_python_decorator_detail(dec_lines)
                    start_ln = node.lineno
                    end_ln = getattr(node, "end_lineno", start_ln) or start_ln
                    if isinstance(node, ast.ClassDef):
                        kind = "class"
                    elif depth > 0:
                        kind = "async method" if isinstance(node, ast.AsyncFunctionDef) else "method"
                    else:
                        kind = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                    symbols.append(SymbolEntry(kind, node.name, start_ln, end_ln, depth, detail))
                    if isinstance(node, ast.ClassDef) or depth == 0:
                        _visit(node.body, depth + 1)

        _visit(tree.body, 0)
        if symbols:
            return symbols
    except SyntaxError:
        pass

    # Lexical fallback for partial / syntax-error Python files
    symbols_lex: list[SymbolEntry] = []
    pending_decs: list[str] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("@"):
            pending_decs.append(stripped)
            continue
        m = re.match(r"^(\s*)(async\s+def|def|class)\s+([A-Za-z_]\w*)", line)
        if m:
            indent_w = len(m.group(1).expandtabs(4))
            depth = 0 if indent_w == 0 else (1 if indent_w <= 4 else 2)
            kind = m.group(2).replace("  ", " ")
            if kind == "def" and depth > 0:
                kind = "method"
            end_ln = _find_indent_end(lines, idx)
            detail = _extract_python_decorator_detail(pending_decs)
            symbols_lex.append(SymbolEntry(kind, m.group(3), idx + 1, end_ln, depth, detail))
            pending_decs = []
        elif stripped and not stripped.startswith("#"):
            pending_decs = []
    return symbols_lex


def extract_gdscript_symbols(lines: list[str]) -> list[SymbolEntry]:
    symbols: list[SymbolEntry] = []
    for idx, line in enumerate(lines):
        m_cls = re.match(r"^\s*class_name\s+([A-Za-z_]\w*)", line)
        if m_cls:
            symbols.append(SymbolEntry("class_name", m_cls.group(1), idx + 1, idx + 1, 0))
            continue
        m_ic = re.match(r"^(\s*)class\s+([A-Za-z_]\w*)", line)
        if m_ic:
            d = 1 if m_ic.group(1) else 0
            symbols.append(SymbolEntry("class", m_ic.group(2), idx + 1, _find_indent_end(lines, idx), d))
            continue
        m_sig = re.match(r"^(\s*)signal\s+([A-Za-z_]\w*)", line)
        if m_sig:
            symbols.append(SymbolEntry("signal", m_sig.group(2), idx + 1, idx + 1, 1 if m_sig.group(1) else 0))
            continue
        m_en = re.match(r"^(\s*)enum\s+([A-Za-z_]\w*)", line)
        if m_en:
            symbols.append(SymbolEntry("enum", m_en.group(2), idx + 1, _find_indent_end(lines, idx), 1 if m_en.group(1) else 0))
            continue
        m_fn = re.match(r"^(\s*)(?:static\s+)?func\s+([A-Za-z_]\w*)", line)
        if m_fn:
            d = 1 if m_fn.group(1) else 0
            symbols.append(SymbolEntry("func", m_fn.group(2), idx + 1, _find_indent_end(lines, idx), d))
    return symbols


def extract_go_symbols(lines: list[str]) -> list[SymbolEntry]:
    deltas = _scan_brace_deltas(lines, "go")
    symbols: list[SymbolEntry] = []
    for idx, line in enumerate(lines):
        m_meth = re.match(r"^func\s+\(([^)]+)\)\s+([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*\(", line)
        if m_meth:
            recv = m_meth.group(1).strip().split()[-1].lstrip("*")
            end_ln = _find_brace_end(lines, deltas, idx)
            symbols.append(SymbolEntry("method", f"{recv}.{m_meth.group(2)}", idx + 1, end_ln, 0))
            continue
        m_fn = re.match(r"^func\s+([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*\(", line)
        if m_fn:
            end_ln = _find_brace_end(lines, deltas, idx)
            symbols.append(SymbolEntry("func", m_fn.group(1), idx + 1, end_ln, 0))
            continue
        m_ty = re.match(r"^type\s+([A-Za-z_]\w*)\s+(struct|interface|\S+)", line)
        if m_ty:
            kind = m_ty.group(2) if m_ty.group(2) in ("struct", "interface") else "type"
            end_ln = _find_brace_end(lines, deltas, idx) if "{" in line else idx + 1
            symbols.append(SymbolEntry(kind, m_ty.group(1), idx + 1, end_ln, 0))
    return symbols


def extract_rust_symbols(lines: list[str]) -> list[SymbolEntry]:
    deltas = _scan_brace_deltas(lines, "rust")
    symbols: list[SymbolEntry] = []
    containers: list[int] = []
    for idx, line in enumerate(lines):
        ln = idx + 1
        while containers and ln > containers[-1]:
            containers.pop()
        m_impl = re.match(r"^\s*(?:unsafe\s+)?impl(?:\s*<[^>]*>)?\s+([^{;]+?)\s*\{", line)
        if m_impl:
            end_ln = _find_brace_end(lines, deltas, idx)
            symbols.append(SymbolEntry("impl", m_impl.group(1).strip(), ln, end_ln, len(containers)))
            if end_ln > ln:
                containers.append(end_ln)
            continue
        m_item = re.match(
            r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:default\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?(?:extern(?:\s+\"[^\"]*\")?\s+)?(fn|struct|enum|trait|type|mod|macro_rules!)\s+([A-Za-z_]\w*)",
            line,
        )
        if m_item:
            kind, name = m_item.group(1), m_item.group(2)
            end_ln = _find_brace_end(lines, deltas, idx) if ("{" in line or kind in ("fn", "struct", "enum", "trait", "mod")) else ln
            symbols.append(SymbolEntry(kind, name, ln, end_ln, len(containers)))
            if kind in ("trait", "mod") and end_ln > ln:
                containers.append(end_ln)
    return symbols


_CLIKE_RETURN_EXCLUDED_LEAD = frozenset(
    {
        "if",
        "else",
        "for",
        "while",
        "do",
        "switch",
        "case",
        "default",
        "return",
        "goto",
        "break",
        "continue",
        "throw",
        "try",
        "catch",
        "namespace",
        "using",
        "typedef",
        "public",
        "private",
        "protected",
        "template",
        "requires",
        "co_return",
        "co_yield",
        "co_await",
    }
)


def _skip_balanced_angles(s: str, start: int) -> int | None:
    if start >= len(s) or s[start] != "<":
        return start
    depth = 0
    for i in range(start, len(s)):
        ch = s[i]
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
            if depth == 0:
                return i + 1
        elif ch in (";", "{"):
            return None
    return None


def _is_cpp_type_definition_line(code: str, match_end: int, lines: list[str], line_idx: int) -> bool:
    """Distinguish C/C++ type definitions (incl. template specializations & C++20 `requires`)
    from variable declarations or return types (`struct config cfg = {0};`, `struct foo *fn()`)."""
    after = code[match_end:].strip()
    if after.startswith("<"):
        closed = _skip_balanced_angles(after, 0)
        if closed is None:
            return False
        after = after[closed:].strip()
    if after:
        if after.startswith(("{", ":", "[[")) or re.match(r"^(?:final|alignas|__attribute__|requires)\b", after):
            return True
        return False
    lim = min(len(lines), line_idx + 5)
    for j in range(line_idx + 1, lim):
        t = lines[j].strip()
        if not t or t.startswith(("#", "//", "/*", "*")):
            continue
        return t.startswith(("{", ":")) or bool(re.match(r"^requires\b", t))
    return False


def _is_standalone_cpp_return_type_line(code: str) -> bool:
    """Detect standalone C/C++ return-type / storage-class lines preceding a multi-line function header
    (e.g., `static void\\nfoo(int x)` or `std::pair<int, int>\\nbar(...)`)."""
    trimmed = code.strip()
    if not trimmed or len(trimmed) > 256:
        return False
    if re.search(r"[;{}()=?]", trimmed) or trimmed.endswith(":"):
        return False
    angle_depth = 0
    for ch in trimmed:
        if ch == "<":
            angle_depth += 1
        elif ch == ">":
            if angle_depth == 0:
                return False
            angle_depth -= 1
        elif ch == "," and angle_depth == 0:
            return False
    if angle_depth != 0:
        return False
    cleaned = re.sub(r'^extern\s+"C"\s*', "", trimmed).strip()
    if not cleaned or not re.search(r"[A-Za-z_]", cleaned):
        return False
    if not re.match(r"^[A-Za-z0-9_:*&<>\[\],\s]+$", cleaned):
        return False
    m_lead = re.match(r"^([A-Za-z_]\w*)", cleaned)
    if m_lead and m_lead.group(1) in _CLIKE_RETURN_EXCLUDED_LEAD:
        return False
    return True


def _strip_c_line_comment(line: str) -> str:
    in_s: str | None = None
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if in_s:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_s:
                in_s = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_s = ch
            i += 1
            continue
        if ch == "/" and i + 1 < n and line[i + 1] == "/":
            return line[:i]
        i += 1
    return line


def extract_c_like_symbols(lines: list[str], dialect: str = "c-cpp") -> list[SymbolEntry]:
    deltas = _scan_brace_deltas(lines, "c")
    symbols: list[SymbolEntry] = []
    containers: list[int] = []
    type_re = re.compile(
        r"^\s*(?:(?:public|private|protected|internal|static|final|abstract|sealed|partial|open|data|export|extern|template\s*<[^>]*>)\s+)*"
        r"(?:(enum)\s+(?:class|struct)\s+([A-Za-z_]\w*)|(class|interface|struct|enum|record|protocol|extension|namespace|object|union|mixin)\s+([A-Za-z_][\w:.]*))"
    )
    swift_kt_fn = re.compile(
        r"^\s*(?:(?:public|private|protected|internal|fileprivate|open|static|class|final|override|suspend|inline|mutating|nonmutating|async)\s+)*"
        r"(?:fun|func)\s+(?:<[^>]*>\s+)?([A-Za-z_][\w.]*)\s*(?:<[^>]*>)?\s*\("
    )
    c_method_re = re.compile(
        r"^\s*(?:(?:public|private|protected|internal|static|final|abstract|virtual|override|async|inline|constexpr|consteval|extern(?:\s+\"C\")?|synchronized|const|unsigned|signed|struct|typename)\s+)*"
        r"(?:[A-Za-z_~][\w:<>,\s*&\[\]?]*\s+)+([A-Za-z_~][\w:]*)\s*(?:<[^>]*>)?\s*\([^;]*\)\s*(?:const\s*)?(?:override\s*)?(?:final\s*)?(?:noexcept(?:\([^)]*\))?\s*)?(?:requires\s+[^{;]+)?(?:throws\s+[^{]+)?(?:\{|$)"
    )
    c_bare_fn_re = re.compile(
        r"^\s*(?:[A-Za-z_]\w*::)*([A-Za-z_~]\w*(?:::[A-Za-z_~]\w*)*)\s*(?:<[^>]*>)?\s*\([^;]*\)\s*(?:const\s*)?(?:override\s*)?(?:final\s*)?(?:noexcept(?:\([^)]*\))?\s*)?(?:requires\s+[^{;]+)?(?:\{|$)"
    )
    skip_kw = frozenset({"if", "for", "while", "switch", "catch", "else", "return", "sizeof", "alignof", "typeof", "delete", "throw", "case"})

    preproc_cont = False
    pending_template_start: int | None = None
    pending_return_start: int | None = None
    pending_return_last: int = -1
    body_end_line = -1

    def _has_body_ahead(start_i: int) -> bool:
        lim = min(len(lines), start_i + 6)
        for j in range(start_i, lim):
            s = _strip_c_line_comment(lines[j]).strip()
            if not s:
                continue
            if "{" in s:
                return True
            if s.endswith(";"):
                return False
        return False

    for idx, line in enumerate(lines):
        ln = idx + 1
        while containers and ln > containers[-1]:
            containers.pop()
        if preproc_cont:
            preproc_cont = line.rstrip().endswith("\\")
            continue
        code = _strip_c_line_comment(line)
        stripped = code.strip()
        if not stripped:
            continue
        if dialect == "c-cpp" and stripped.startswith("#"):
            preproc_cont = line.rstrip().endswith("\\")
            continue
        if stripped.startswith(("//", "/*", "*", "@", "import ", "package ", "using ")):
            continue
        if ln <= body_end_line:
            continue
        if re.match(r"^\s*template\s*<", code):
            if pending_template_start is None:
                pending_template_start = ln
            closed = _skip_balanced_angles(code, code.find("<"))
            if closed is None or not code[closed:].strip():
                continue
            code = code[closed:]
            stripped = code.strip()

        if pending_return_start is not None and (ln - pending_return_last) > 2:
            pending_return_start = None

        sym_start = pending_template_start or ln

        m_ty = type_re.match(code)
        if m_ty:
            t_kind = m_ty.group(1) or m_ty.group(3)
            t_name = m_ty.group(2) or m_ty.group(4)
            if dialect != "c-cpp" or t_kind == "namespace" or _is_cpp_type_definition_line(code, m_ty.end(), lines, idx):
                pending_template_start = None
                pending_return_start = None
                end_ln = _find_brace_end(lines, deltas, idx) if _has_body_ahead(idx) else ln
                symbols.append(SymbolEntry(t_kind, t_name, sym_start, end_ln, len(containers)))
                if end_ln > ln and t_kind != "enum":
                    containers.append(end_ln)
                continue

        if dialect in ("kotlin", "swift"):
            m_sk = swift_kt_fn.match(code)
            if m_sk:
                pending_template_start = None
                pending_return_start = None
                end_ln = _find_brace_end(lines, deltas, idx) if "{" in code else ln
                symbols.append(SymbolEntry("func", m_sk.group(1), sym_start, end_ln, len(containers)))
                if end_ln > ln:
                    body_end_line = max(body_end_line, end_ln)
                continue

        m_fn = c_method_re.match(code)
        if not m_fn and dialect == "c-cpp" and pending_return_start is not None:
            m_fn = c_bare_fn_re.match(code)

        if m_fn and not stripped.endswith(";"):
            name = m_fn.group(1)
            if name not in skip_kw and not stripped.startswith(("return ", "throw ", "if ", "for ", "while ", "switch ")):
                if _has_body_ahead(idx):
                    end_ln = _find_brace_end(lines, deltas, idx)
                    fn_start = pending_return_start or sym_start
                    pending_template_start = None
                    pending_return_start = None
                    kind = "method" if (containers or "::" in name) else "function"
                    symbols.append(SymbolEntry(kind, name, fn_start, end_ln, len(containers)))
                    body_end_line = max(body_end_line, end_ln)
                    continue

        if dialect == "c-cpp" and _is_standalone_cpp_return_type_line(code):
            if pending_return_start is None:
                pending_return_start = sym_start
            pending_return_last = ln
            continue

        pending_template_start = None
        pending_return_start = None
    return symbols


# ---------------------------------------------------------------------------
# Objective-C, Lua & Makefile Outliners (agy-fast v0.4.1 `objc-lua-make.ts`)
# ---------------------------------------------------------------------------

def _skip_balanced_group(s: str, start: int, open_ch: str, close_ch: str) -> int:
    i = start
    d = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch in ('"', "'"):
            i += 1
            while i < n:
                if s[i] == "\\":
                    i += 2
                elif s[i] == ch:
                    i += 1
                    break
                else:
                    i += 1
            continue
        if ch == open_ch:
            d += 1
        elif ch == close_ch:
            d -= 1
            if d == 0:
                return i + 1
        i += 1
    return i


def _parse_objc_selector(header: str) -> str | None:
    s = header.strip()
    if not s or s[0] not in ("-", "+"):
        return None
    sign = s[0]
    i = 1
    n = len(s)

    def _skip() -> None:
        nonlocal i
        while i < n and s[i].isspace():
            i += 1
        if i < n and s[i] == "(":
            i = _skip_balanced_group(s, i, "(", ")")
            while i < n and s[i].isspace():
                i += 1

    def _ident() -> str | None:
        nonlocal i
        st = i
        if i < n and (s[i].isalpha() or s[i] == "_"):
            while i < n and (s[i].isalnum() or s[i] == "_"):
                i += 1
            return s[st:i]
        return None

    _skip()
    parts: list[str] = []
    while i < n:
        while i < n and s[i].isspace():
            i += 1
        if i >= n or s[i] == ",":
            break
        if s[i] == "(":
            i = _skip_balanced_group(s, i, "(", ")")
            continue
        if s[i] == "[":
            i = _skip_balanced_group(s, i, "[", "]")
            continue
        ident = _ident()
        while i < n and s[i].isspace():
            i += 1
        if i < n and s[i] == ":":
            parts.append(f"{ident}:" if ident else ":")
            i += 1
            _skip()
            _ident()
        elif ident:
            if not parts:
                parts.append(ident)
                break
            if i < n and s[i] == "(":
                i = _skip_balanced_group(s, i, "(", ")")
        else:
            i += 1
    return f"{sign}[{''.join(parts)}]" if parts else None


def _strip_objc_header_line(line: str, state: dict[str, bool]) -> tuple[str, int, int]:
    out: list[str] = []
    semi_idx = -1
    brace_idx = -1
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        nxt = line[i + 1] if i + 1 < n else ""
        if state["in_block_comment"]:
            if ch == "*" and nxt == "/":
                state["in_block_comment"] = False
                out.append(" ")
                i += 2
                continue
            i += 1
            continue
        if ch == "/" and nxt == "/":
            break
        if ch == "/" and nxt == "*":
            state["in_block_comment"] = True
            out.append(" ")
            i += 2
            continue
        if ch in ('"', "'"):
            out.append(ch)
            i += 1
            while i < n:
                c = line[i]
                out.append(c)
                if c == "\\" and i + 1 < n:
                    i += 1
                    out.append(line[i])
                elif c == ch:
                    i += 1
                    break
                i += 1
            continue
        if ch == ";" and semi_idx < 0 and brace_idx < 0:
            semi_idx = len(out)
        if ch == "{" and brace_idx < 0 and semi_idx < 0:
            brace_idx = len(out)
        out.append(ch)
        i += 1
    return "".join(out), semi_idx, brace_idx


def _update_paren_depth(clean: str, depth: int) -> int:
    i = 0
    n = len(clean)
    while i < n:
        ch = clean[i]
        if ch in ('"', "'"):
            i += 1
            while i < n:
                if clean[i] == "\\":
                    i += 2
                elif clean[i] == ch:
                    i += 1
                    break
                else:
                    i += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        i += 1
    return depth


def _collect_objc_method_header(
    lines: list[str], start_idx: int, decl_only: bool
) -> tuple[str, int, bool] | None:
    parts: list[str] = []
    lim = min(len(lines), start_idx + 40)
    cmt_state = {"in_block_comment": False}
    header_end = start_idx + 1
    paren_depth = 0
    saw_brace = False
    for i in range(start_idx, lim):
        if i > start_idx and not cmt_state["in_block_comment"] and paren_depth == 0:
            raw_trim = lines[i].lstrip()
            if re.match(r"^@end\b", raw_trim) or re.match(r"^[-+]\s*(?:\(|[A-Za-z_])", raw_trim):
                break
        clean, semi_idx, brace_idx = _strip_objc_header_line(lines[i], cmt_state)
        if semi_idx >= 0 and (brace_idx < 0 or semi_idx < brace_idx):
            if not decl_only:
                return None
            parts.append(clean[:semi_idx])
            header_end = i + 1
            break
        if brace_idx >= 0:
            if decl_only:
                return None
            parts.append(clean[:brace_idx])
            header_end = i + 1
            saw_brace = True
            break
        parts.append(clean)
        paren_depth = _update_paren_depth(clean, paren_depth)
        if clean.strip():
            header_end = i + 1
    sel = _parse_objc_selector(" ".join(parts))
    return (sel, header_end, saw_brace) if sel else None


def extract_objc_symbols(lines: list[str]) -> list[SymbolEntry]:
    """Objective-C / Objective-C++ outliner (`.m`, `.mm`, and ObjC `.h` headers)."""
    syms: list[SymbolEntry] = []
    spans: list[tuple[int, int]] = []
    deltas = _scan_brace_deltas(lines, "c")
    container_re = re.compile(
        r"^\s*@(interface|implementation|protocol)\s+([A-Za-z_]\w*)(?:\s*<[^>;{}]*>)?(?:\s*\(\s*([A-Za-z_]\w*)?\s*\))?"
    )
    active: dict[str, Any] | None = None
    preproc_cont = False
    cmt_state = {"in_block_comment": False}

    for i, line in enumerate(lines):
        ln = i + 1
        if preproc_cont or (not cmt_state["in_block_comment"] and line.lstrip().startswith("#")):
            preproc_cont = line.rstrip().endswith("\\")
            continue
        clean, _, _ = _strip_objc_header_line(line, cmt_state)
        open_b, close_b, _ = deltas[i]
        trimmed = clean.strip()
        if not trimmed:
            continue

        if active is not None and re.match(r"^@end\b", trimmed):
            active["entry"].end_line = ln
            spans.append((active["entry"].start_line, ln))
            active = None
            continue

        if active is None:
            m = container_re.match(trimmed)
            if m:
                kind, cname, cat = m.group(1), m.group(2), m.group(3)
                after = trimmed[m.end() :].strip()
                if kind == "protocol" and after.startswith((";", ",")):
                    continue
                full_name = f"{cname}({cat})" if cat is not None else cname
                entry = SymbolEntry(kind, full_name, ln, ln, 0)
                syms.append(entry)
                active = {
                    "entry": entry,
                    "decl_only": kind != "implementation",
                    "braces": max(0, open_b - close_b),
                    "skip_to": -1,
                }
            continue

        if ln <= active["skip_to"]:
            continue
        if active["braces"] == 0 and re.match(r"^[-+]\s*(?:\(|[A-Za-z_])", trimmed):
            hdr = _collect_objc_method_header(lines, i, active["decl_only"])
            if hdr:
                sel, hdr_end, saw_brace = hdr
                end_ln = hdr_end if (active["decl_only"] or not saw_brace) else _find_brace_end(lines, deltas, i)
                syms.append(SymbolEntry("method", sel, ln, end_ln, 1))
                active["skip_to"] = end_ln
                continue
        active["braces"] = max(0, active["braces"] + open_b - close_b)

    if active is not None:
        active["entry"].end_line = len(lines)
        spans.append((active["entry"].start_line, len(lines)))

    c_lines = list(lines)
    for s_ln, e_ln in spans:
        for k in range(max(0, s_ln - 1), min(len(c_lines), e_ln)):
            c_lines[k] = ""
    combined = syms + extract_c_like_symbols(c_lines, "c-cpp")
    combined.sort(key=lambda x: (x.start_line, x.depth))
    return combined


def _lua_long_open(line: str, pos: int) -> tuple[str, int] | None:
    if pos >= len(line) or line[pos] != "[":
        return None
    k = pos + 1
    max_k = min(len(line), pos + 17)
    while k < max_k and line[k] == "=":
        k += 1
    if k < len(line) and line[k] == "[":
        return f"]{'=' * (k - pos - 1)}]", k + 1
    return None


def extract_lua_symbols(lines: list[str]) -> list[SymbolEntry]:
    """Lua outliner with per-frame `await_do`, `repeat`/`until`, and capped long-bracket scanning."""
    symbols: list[SymbolEntry] = []
    long_close: str | None = None
    stack: list[dict[str, Any]] = []
    fn_depth = 0
    fn_re = re.compile(r"^(?:local\s+)?function\s+([A-Za-z_]\w*(?:[.:][A-Za-z_]\w*)*)\s*\(")
    assign_re = re.compile(r"^(?:local\s+)?([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*=\s*function\s*\(")

    for i, line in enumerate(lines):
        ln = i + 1
        code_parts: list[str] = []
        p = 0
        n = len(line)
        while p < n:
            if long_close is not None:
                idx = line.find(long_close, p)
                if idx < 0:
                    break
                p = idx + len(long_close)
                long_close = None
                code_parts.append(" ")
                continue
            ch = line[p]
            if ch == "-" and p + 1 < n and line[p + 1] == "-":
                lb = _lua_long_open(line, p + 2)
                if lb is None:
                    break
                long_close, p = lb
            elif ch in ('"', "'"):
                p += 1
                while p < n:
                    if line[p] == "\\":
                        p += 2
                    elif line[p] == ch:
                        p += 1
                        break
                    else:
                        p += 1
                code_parts.append('""')
            else:
                lb = _lua_long_open(line, p)
                if lb is not None:
                    long_close, p = lb
                    code_parts.append('""')
                else:
                    code_parts.append(ch)
                    p += 1
        code = "".join(code_parts)
        trimmed = code.strip()
        if not trimmed:
            continue

        named: SymbolEntry | None = None
        m = fn_re.match(trimmed) or assign_re.match(trimmed)
        if m:
            name = m.group(1)
            named = SymbolEntry("method" if ":" in name else "function", name, ln, ln, min(2, fn_depth))
            symbols.append(named)

        prev = ""
        attached = False
        t = 0
        cn = len(code)
        while t < cn:
            if not (code[t].isalpha() or code[t] == "_"):
                if not code[t].isspace():
                    prev = code[t]
                t += 1
                continue
            st = t
            while t < cn and (code[t].isalnum() or code[t] == "_"):
                t += 1
            w = code[st:t]
            if prev not in (".", ":"):
                if w == "function":
                    if named is not None and not attached:
                        attached = True
                        stack.append({"kind": "fn", "sym": named})
                    else:
                        stack.append({"kind": "fn", "sym": None})
                    fn_depth += 1
                elif w == "if":
                    stack.append({"kind": "blk", "await_do": False})
                elif w in ("for", "while"):
                    stack.append({"kind": "blk", "await_do": True})
                elif w == "do":
                    if stack and stack[-1]["kind"] == "blk" and stack[-1].get("await_do"):
                        stack[-1]["await_do"] = False
                    else:
                        stack.append({"kind": "blk", "await_do": False})
                elif w == "repeat":
                    stack.append({"kind": "rep"})
                elif w == "until":
                    for s_i in range(len(stack) - 1, -1, -1):
                        if stack[s_i]["kind"] == "rep":
                            stack.pop(s_i)
                            break
                elif w == "end":
                    if stack:
                        top = stack.pop()
                        if top["kind"] == "fn":
                            fn_depth = max(0, fn_depth - 1)
                            if top.get("sym") is not None:
                                top["sym"].end_line = ln
            prev = w

    for frame in stack:
        if frame.get("sym") is not None:
            frame["sym"].end_line = len(lines)
    return symbols


_MAKE_SPECIAL_RE = re.compile(
    r"^\.(?:PHONY|SUFFIXES|DEFAULT|PRECIOUS|INTERMEDIATE|SECONDARY|SECONDEXPANSION|"
    r"DELETE_ON_ERROR|IGNORE|LOW_RESOLUTION_TIME|SILENT|EXPORT_ALL_VARIABLES|"
    r"NOTPARALLEL|ONESHELL|POSIX|NOEXPORT|MAKE)$"
)


def _has_balanced_make_delims(s: str) -> bool:
    p = 0
    b = 0
    for ch in s:
        if ch == "(":
            p += 1
        elif ch == ")":
            p -= 1
            if p < 0:
                return False
        elif ch == "{":
            b += 1
        elif ch == "}":
            b -= 1
            if b < 0:
                return False
    return p == 0 and b == 0


def extract_makefile_symbols(lines: list[str]) -> list[SymbolEntry]:
    """Makefile / `*.mk` / `*.mak` outliner (`::` rules, `::=`/`:::=` assigns, `define`, backslash clamping)."""
    symbols: list[SymbolEntry] = []
    define_re = re.compile(r"^\s*(?:export\s+|override\s+)*define\s+([A-Za-z0-9_.-]+)")
    assign_re = re.compile(r"^\s*(?:export\s+|override\s+|private\s+)*[A-Za-z0-9_.-]+\s*(?:\+|::?:?|\?|!)?=")
    lhs_re = re.compile(r"^[A-Za-z0-9_./$(){}%-]+(?:[ \t]+[A-Za-z0-9_./$(){}%-]+)*$")
    n = len(lines)

    def _skip_blank_or_hash(idx: int) -> int:
        while idx < n and (not lines[idx].strip() or lines[idx].lstrip().startswith("#")):
            idx += 1
        return idx

    i = 0
    while i < n:
        line = lines[i]
        trimmed = line.strip()
        if not trimmed or trimmed.startswith("#") or line.startswith("\t"):
            i += 1
            continue
        dm = define_re.match(line)
        if dm:
            j = i + 1
            while j < n and not re.match(r"^\s*endef\b", lines[j]):
                j += 1
            symbols.append(SymbolEntry("macro", dm.group(1), i + 1, j + 1 if j < n else i + 1, 0))
            i = j + 1 if j < n else i + 1
            continue
        if re.match(r"^(?:vpath|-?s?include)\s", trimmed):
            while i < n and lines[i].rstrip().endswith("\\"):
                i += 1
            i += 1
            continue
        if assign_re.match(line):
            while i < n and lines[i].rstrip().endswith("\\"):
                i += 1
            i += 1
            continue
        colon = line.find(":")
        if colon > 0 and not line.startswith(" "):
            is_dbl = colon + 1 < len(line) and line[colon + 1] == ":"
            after_idx = colon + (2 if is_dbl else 1)
            after_ch = line[after_idx] if after_idx < len(line) else ""
            if after_ch not in ("=", ":"):
                lhs = line[:colon].rstrip()
                rhs = line[after_idx:]
                if lhs and lhs_re.match(lhs) and _has_balanced_make_delims(lhs) and not assign_re.match(rhs):
                    name = re.sub(r"[ \t]+", " ", lhs)
                    j = i
                    while j < n and lines[j].rstrip().endswith("\\"):
                        j += 1
                    if _MAKE_SPECIAL_RE.match(name.split(" ", 1)[0]):
                        i = j + 1
                        continue
                    start_ln = i + 1
                    j += 1
                    end_ln = min(n, j)
                    while j < n:
                        if lines[j].startswith("\t"):
                            while j + 1 < n and lines[j].rstrip().endswith("\\"):
                                j += 1
                            j += 1
                            end_ln = min(n, j)
                            continue
                        nxt = _skip_blank_or_hash(j)
                        if nxt > j and nxt < n and lines[nxt].startswith("\t"):
                            j = nxt
                            continue
                        break
                    symbols.append(SymbolEntry("target", name, start_ln, end_ln, 0))
                    i = j
                    continue
        i += 1
    return symbols


def extract_css_symbols(lines: list[str], line_offset: int = 0) -> list[SymbolEntry]:
    deltas = _scan_brace_deltas(lines, "css")
    symbols: list[SymbolEntry] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith(("/*", "*", "//")):
            continue
        depth_before = deltas[idx - 1][2] if idx > 0 else 0
        if stripped.startswith(("@media", "@keyframes", "@layer", "@supports", "@container", "@font-face")):
            end_ln = _find_brace_end(lines, deltas, idx)
            symbols.append(SymbolEntry("at-rule", stripped.split("{", 1)[0].strip()[:80], idx + 1 + line_offset, end_ln + line_offset, depth_before))
        elif depth_before == 0 and "{" in stripped and not stripped.startswith("--"):
            sel = stripped.split("{", 1)[0].strip()[:80]
            if sel:
                end_ln = _find_brace_end(lines, deltas, idx)
                symbols.append(SymbolEntry("selector", sel, idx + 1 + line_offset, end_ln + line_offset, 0))
    return symbols


def extract_html_symbols(lines: list[str]) -> list[SymbolEntry]:
    symbols: list[SymbolEntry] = []
    tag_re = re.compile(r"^\s*<(section|main|header|footer|nav|article|aside|form|dialog|template|script|style)\b([^>]*)>", re.I)
    id_re = re.compile(r'\bid=["\']([^"\']+)["\']', re.I)
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        m = tag_re.match(line)
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2)
            id_m = id_re.search(attrs)
            label = f"<{tag}#{id_m.group(1)}>" if id_m else f"<{tag}>"
            close_pat = re.compile(rf"</{tag}\s*>", re.I)
            end_ln = i + 1
            if not close_pat.search(line):
                for j in range(i + 1, n):
                    if close_pat.search(lines[j]):
                        end_ln = j + 1
                        break
            symbols.append(SymbolEntry("block", label, i + 1, end_ln, 0))
            if tag == "script" and end_ln > i + 1:
                inner = extract_ts_js_symbols(lines[i + 1 : end_ln - 1], line_offset=i + 1)
                for sym in inner:
                    sym.depth += 1
                    symbols.append(sym)
                i = end_ln
                continue
            if tag == "style" and end_ln > i + 1:
                inner_css = extract_css_symbols(lines[i + 1 : end_ln - 1], line_offset=i + 1)
                for sym in inner_css[:30]:
                    sym.depth += 1
                    symbols.append(sym)
                i = end_ln
                continue
        i += 1
    return symbols


def extract_sfc_symbols(lines: list[str], framework: str = "vue") -> list[SymbolEntry]:
    """Vue / Svelte Single-File Component outliner (extracts <script>, <template>, <style> + inner symbols)."""
    symbols: list[SymbolEntry] = []
    block_re = re.compile(r"^\s*<(script|template|style)\b([^>]*)>", re.I)
    i = 0
    n = len(lines)
    while i < n:
        m = block_re.match(lines[i])
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2).strip()
            close_re = re.compile(rf"</{tag}\s*>", re.I)
            end_ln = i + 1
            if not close_re.search(lines[i]):
                for j in range(i + 1, n):
                    if close_re.search(lines[j]):
                        end_ln = j + 1
                        break
            label = f"<{tag}{' ' + attrs if attrs else ''}>"
            symbols.append(SymbolEntry(framework, label[:80], i + 1, end_ln, 0))
            if tag == "script" and end_ln > i + 1:
                for sym in extract_ts_js_symbols(lines[i + 1 : end_ln - 1], line_offset=i + 1):
                    sym.depth += 1
                    symbols.append(sym)
            elif tag == "style" and end_ln > i + 1:
                for sym in extract_css_symbols(lines[i + 1 : end_ln - 1], line_offset=i + 1)[:25]:
                    sym.depth += 1
                    symbols.append(sym)
            i = end_ln
            continue
        i += 1
    if not symbols:
        return extract_html_symbols(lines)
    return symbols


def extract_astro_symbols(lines: list[str]) -> list[SymbolEntry]:
    symbols: list[SymbolEntry] = []
    if lines and lines[0].strip() == "---":
        end_fm = 1
        for j in range(1, len(lines)):
            if lines[j].strip() == "---":
                end_fm = j + 1
                break
        symbols.append(SymbolEntry("frontmatter", "---", 1, end_fm, 0))
        if end_fm > 2:
            for sym in extract_ts_js_symbols(lines[1 : end_fm - 1], line_offset=1):
                sym.depth += 1
                symbols.append(sym)
        if end_fm < len(lines):
            for sym in extract_html_symbols(lines[end_fm:]):
                sym.start_line += end_fm
                sym.end_line += end_fm
                symbols.append(sym)
        return symbols
    return extract_html_symbols(lines)


def extract_shell_symbols(lines: list[str]) -> list[SymbolEntry]:
    deltas = _scan_brace_deltas(lines, "shell")
    symbols: list[SymbolEntry] = []
    fn_re = re.compile(r"^\s*(?:function\s+([A-Za-z_][\w-]*)(?:\s*\(\s*\))?|([A-Za-z_][\w-]*)\s*\(\s*\))\s*\{?")
    for idx, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        m = fn_re.match(line)
        if m:
            name = m.group(1) or m.group(2)
            end_ln = _find_brace_end(lines, deltas, idx)
            symbols.append(SymbolEntry("func", name, idx + 1, end_ln, 0))
    return symbols


def extract_markdown_symbols(lines: list[str]) -> list[SymbolEntry]:
    symbols: list[SymbolEntry] = []
    in_fence = False
    for idx, line in enumerate(lines):
        s = line.strip()
        if s.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", line)
        if m:
            lvl = len(m.group(1))
            symbols.append(SymbolEntry(f"h{lvl}", m.group(2).strip()[:90], idx + 1, idx + 1, max(0, lvl - 1)))
    # Compute section end_lines
    n = len(lines)
    for i, sym in enumerate(symbols):
        sym.end_line = n
        for j in range(i + 1, len(symbols)):
            if symbols[j].depth <= sym.depth:
                sym.end_line = max(sym.start_line, symbols[j].start_line - 1)
                break
    return symbols


def extract_json_yaml_symbols(lines: list[str], is_json: bool = False) -> list[SymbolEntry]:
    symbols: list[SymbolEntry] = []
    if is_json:
        deltas = _scan_brace_deltas(lines, "json")
        key_re = re.compile(r'^(\s*)"([^"]+)"\s*:')
        for idx, line in enumerate(lines):
            m = key_re.match(line)
            if m:
                indent_w = len(m.group(1).expandtabs(2))
                depth = min(2, indent_w // 2)
                if depth <= 2:
                    end_ln = _find_brace_end(lines, deltas, idx) if "{" in line else idx + 1
                    symbols.append(SymbolEntry("key", m.group(2), idx + 1, end_ln, max(0, depth - 1)))
        return symbols
    # YAML
    key_re = re.compile(r'^([ \t]*)([A-Za-z0-9_./"@$-]+)\s*:(?:\s|$)')
    for idx, line in enumerate(lines):
        s = line.strip()
        if not s or s.startswith("#") or s in ("---", "..."):
            continue
        m = key_re.match(line)
        if m:
            indent_w = len(m.group(1).expandtabs(2))
            if indent_w <= 4:
                depth = 0 if indent_w == 0 else 1
                end_ln = _find_indent_end(lines, idx)
                symbols.append(SymbolEntry("key", m.group(2), idx + 1, end_ln, depth))
    return symbols


def extract_sql_symbols(lines: list[str]) -> list[SymbolEntry]:
    symbols: list[SymbolEntry] = []
    sql_re = re.compile(
        r"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:TEMP(?:ORARY)?\s+)?(?:UNIQUE\s+)?(?:MATERIALIZED\s+)?"
        r"(TABLE|VIEW|FUNCTION|PROCEDURE|TRIGGER|INDEX|SCHEMA|TYPE|EXTENSION|POLICY)\s+"
        r"(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"`\[\]]+)",
        re.I,
    )
    for idx, line in enumerate(lines):
        m = sql_re.match(line)
        if m:
            end_ln = idx + 1
            for j in range(idx, min(len(lines), idx + 200)):
                if ";" in lines[j]:
                    end_ln = j + 1
                    break
            symbols.append(SymbolEntry(m.group(1).lower(), m.group(2), idx + 1, end_ln, 0))
    return symbols


def extract_dockerfile_symbols(lines: list[str]) -> list[SymbolEntry]:
    symbols: list[SymbolEntry] = []
    for idx, line in enumerate(lines):
        m_from = re.match(r"^\s*FROM\s+([^\s]+)(?:\s+AS\s+([A-Za-z0-9_.-]+))?", line, re.I)
        if m_from:
            name = m_from.group(2) or m_from.group(1)
            symbols.append(SymbolEntry("stage", name, idx + 1, idx + 1, 0))
            continue
        m_inst = re.match(r"^\s*(ARG|ENV|EXPOSE|VOLUME|WORKDIR|ENTRYPOINT|CMD|HEALTHCHECK)\s+(.+)", line, re.I)
        if m_inst:
            symbols.append(SymbolEntry(m_inst.group(1).upper(), m_inst.group(2).strip()[:64], idx + 1, idx + 1, 1))
    return symbols


def extract_proto_symbols(lines: list[str]) -> list[SymbolEntry]:
    deltas = _scan_brace_deltas(lines, "c")
    symbols: list[SymbolEntry] = []
    containers: list[int] = []
    for idx, line in enumerate(lines):
        ln = idx + 1
        while containers and ln > containers[-1]:
            containers.pop()
        m = re.match(r"^\s*(message|service|enum|oneof|extend)\s+([A-Za-z_]\w*)", line)
        if m:
            end_ln = _find_brace_end(lines, deltas, idx)
            symbols.append(SymbolEntry(m.group(1), m.group(2), ln, end_ln, len(containers)))
            if end_ln > ln:
                containers.append(end_ln)
            continue
        m_rpc = re.match(r"^\s*rpc\s+([A-Za-z_]\w*)\s*\(", line)
        if m_rpc:
            symbols.append(SymbolEntry("rpc", m_rpc.group(1), ln, ln, len(containers)))
    return symbols


def extract_graphql_symbols(lines: list[str]) -> list[SymbolEntry]:
    deltas = _scan_brace_deltas(lines, "c")
    symbols: list[SymbolEntry] = []
    for idx, line in enumerate(lines):
        m = re.match(r"^\s*(?:extend\s+)?(type|interface|input|enum|union|scalar|schema|directive|query|mutation|subscription|fragment)\s+(@?[A-Za-z_]\w*)", line)
        if m:
            end_ln = _find_brace_end(lines, deltas, idx) if "{" in line else idx + 1
            symbols.append(SymbolEntry(m.group(1), m.group(2), idx + 1, end_ln, 0))
    return symbols


def extract_terraform_symbols(lines: list[str]) -> list[SymbolEntry]:
    deltas = _scan_brace_deltas(lines, "c")
    symbols: list[SymbolEntry] = []
    for idx, line in enumerate(lines):
        m = re.match(r'^\s*(resource|data|module|variable|output|provider|locals|terraform)\b(?:\s+"([^"]+)")?(?:\s+"([^"]+)")?', line)
        if m:
            parts = [p for p in (m.group(2), m.group(3)) if p]
            name = ".".join(parts) if parts else m.group(1)
            end_ln = _find_brace_end(lines, deltas, idx)
            symbols.append(SymbolEntry(m.group(1), name, idx + 1, end_ln, 0))
    return symbols


def extract_symbols_from_lines(file_path: str | Path, lines: list[str]) -> list[SymbolEntry]:
    p = Path(file_path)
    base = p.name.lower()
    ext = p.suffix.lower()

    if base in ("dockerfile", "containerfile") or base.startswith(("dockerfile.", "containerfile.")) or ext in (".dockerfile", ".containerfile"):
        return extract_dockerfile_symbols(lines)

    if base in ("makefile", "gnumakefile") or base.startswith("makefile.") or ext in (".mk", ".mak"):
        return extract_makefile_symbols(lines)

    if ext in (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"):
        return extract_ts_js_symbols(lines)
    if ext in (".html", ".htm"):
        return extract_html_symbols(lines)
    if ext == ".vue":
        return extract_sfc_symbols(lines, "vue")
    if ext == ".svelte":
        return extract_sfc_symbols(lines, "svelte")
    if ext == ".astro":
        return extract_astro_symbols(lines)
    if ext in (".css", ".scss", ".less", ".pcss"):
        return extract_css_symbols(lines)
    if ext in (".py", ".pyi"):
        return extract_python_symbols(lines)
    if ext == ".gd":
        return extract_gdscript_symbols(lines)
    if ext == ".go":
        return extract_go_symbols(lines)
    if ext == ".rs":
        return extract_rust_symbols(lines)
    if ext == ".h":
        if any(re.match(r"^\s*@(?:interface|protocol|implementation)\b", l) for l in lines):
            return extract_objc_symbols(lines)
        return extract_c_like_symbols(lines, "c-cpp")
    if ext in (".m", ".mm"):
        return extract_objc_symbols(lines)
    if ext == ".lua":
        return extract_lua_symbols(lines)
    if ext in (".java", ".kt", ".kts", ".cs", ".swift", ".c", ".cc", ".cpp", ".cxx", ".hh", ".hpp", ".hxx", ".dart"):
        dialect = {".cs": "csharp", ".java": "java", ".kt": "kotlin", ".kts": "kotlin", ".swift": "swift", ".dart": "dart"}.get(ext, "c-cpp")
        return extract_c_like_symbols(lines, dialect)
    if ext in (".sh", ".bash", ".zsh"):
        return extract_shell_symbols(lines)
    if ext in (".md", ".mdx"):
        return extract_markdown_symbols(lines)
    if ext == ".json":
        return extract_json_yaml_symbols(lines, is_json=True)
    if ext in (".yaml", ".yml"):
        return extract_json_yaml_symbols(lines, is_json=False)
    if ext == ".sql":
        return extract_sql_symbols(lines)
    if ext == ".proto":
        return extract_proto_symbols(lines)
    if ext in (".graphql", ".gql", ".graphqls"):
        return extract_graphql_symbols(lines)
    if ext in (".tf", ".tfvars", ".hcl"):
        return extract_terraform_symbols(lines)
    return extract_ts_js_symbols(lines)


def extract_symbols(file_path: str | Path, content: str) -> list[SymbolEntry]:
    norm = content[1:] if content.startswith("\ufeff") else content
    return extract_symbols_from_lines(file_path, norm.replace("\r\n", "\n").split("\n"))


# ---------------------------------------------------------------------------
# Standard outline & signatures-only `mode="skeleton"` (skeleton.ts parity)
# ---------------------------------------------------------------------------

def _cap_line(line: str, max_len: int = 140) -> str:
    return line if len(line) <= max_len else line[: max_len - 3] + "..."


def _extract_imports_summary(lines: list[str], ext: str) -> list[str]:
    imports: list[str] = []
    for line in lines[:120]:
        s = line.strip()
        if not s:
            continue
        if ext in (".py", ".pyi"):
            if re.match(r"^(?:import\s+|from\s+\S+\s+import\s+)", s):
                imports.append(_cap_line(s))
        elif ext in (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"):
            if re.match(r"^import\b(?!\s*\()", s) or re.match(r"^(?:const|let|var)\s+[^=]+=\s*require\s*\(", s):
                imports.append(_cap_line(s))
        elif ext == ".go":
            if s.startswith("import "):
                imports.append(_cap_line(s))
        elif ext == ".rs":
            if re.match(r"^(?:pub(?:\([^)]*\))?\s+)?use\s+", s):
                imports.append(_cap_line(s))
        elif ext in (".java", ".kt", ".kts", ".cs", ".swift", ".c", ".cpp", ".cc", ".h", ".hpp", ".dart", ".m", ".mm"):
            if re.match(r"^(?:import\s+|using\s+|#include\s+|#import\s+|@import\s+)", s):
                imports.append(_cap_line(s))
        elif ext == ".lua":
            if re.match(r"^(?:local\s+\S+\s*=\s*)?require\s*[(\"'[]", s):
                imports.append(_cap_line(s))
    return imports[:18]


def _extract_signature_lines(lines: list[str], sym: SymbolEntry, ext: str) -> str:
    """Extract clean signature header for a symbol without its implementation body."""
    s_idx = max(0, sym.start_line - 1)
    e_idx = min(len(lines), sym.end_line)
    # Grab up to 4 lines for multi-line parameter signatures
    sig_parts: list[str] = []
    for j in range(s_idx, min(e_idx, s_idx + 5)):
        ln = lines[j].rstrip()
        sig_parts.append(ln)
        stripped = ln.strip()
        if ext in (".py", ".pyi", ".gd"):
            if stripped.endswith(":"):
                break
        else:
            if "{" in stripped or stripped.endswith(";"):
                break
    raw_sig = "\n".join(sig_parts)
    if ext in (".py", ".pyi", ".gd"):
        # Replace body with `...`
        indent = "  " * sym.depth
        header_line = _cap_line(sig_parts[0].strip(), 135)
        if len(sig_parts) > 1:
            joined = re.sub(r"\s+", " ", " ".join(p.strip() for p in sig_parts))
            header_line = _cap_line(joined, 135)
        span = f"L{sym.start_line}-L{sym.end_line}" if sym.end_line > sym.start_line else f"L{sym.start_line}"
        if sym.kind in ("class",):
            return f"{indent}{header_line}  # {span}"
        return f"{indent}{header_line} ...  # {span}"
    if ext == ".lua":
        indent = "  " * sym.depth
        joined = re.sub(r"\s+", " ", sig_parts[0].strip())
        span = f"L{sym.start_line}-L{sym.end_line}" if sym.end_line > sym.start_line else f"L{sym.start_line}"
        return f"{indent}{_cap_line(joined, 135)} ... end  -- {span}"
    # Brace languages: collapse `{ ... }` body
    joined = re.sub(r"\s+", " ", " ".join(p.strip() for p in sig_parts))
    if "{" in joined:
        joined = joined.split("{", 1)[0].rstrip() + " { ... }"
    indent = "  " * sym.depth
    span = f"L{sym.start_line}-L{sym.end_line}" if sym.end_line > sym.start_line else f"L{sym.start_line}"
    return f"{indent}{_cap_line(joined, 135)}  // {span}"


def build_skeleton_section(
    rel_path: str,
    abs_path: str | Path,
    lines: list[str],
    symbols: list[SymbolEntry],
    header_suffix: str = "",
) -> dict[str, Any]:
    """Build signatures-only skeleton section (imports + signatures without function bodies)."""
    ext = Path(abs_path).suffix.lower()
    header = f"## Skeleton: {rel_path} ({len(lines)} lines){header_suffix}"
    supported_skeleton = {
        ".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs",
        ".py", ".pyi", ".go", ".rs", ".java", ".kt", ".kts", ".cs", ".swift",
        ".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".hh", ".hxx", ".dart", ".gd",
        ".m", ".mm", ".lua",
    }
    if ext not in supported_skeleton:
        # Fallback gracefully to standard outline for markup/yaml/sql/md
        return format_standard_outline_section(rel_path, lines, symbols, header_suffix)
    if not symbols:
        return {"kind": "static", "header": header, "full_text": f"{header}\n(no top-level symbols detected)"}

    blocks: list[str] = []
    imports = _extract_imports_summary(lines, ext)
    if imports:
        blocks.append("\n".join(imports))
    for sym in symbols:
        blocks.append(_extract_signature_lines(lines, sym, ext))
    full_text = header + "\n" + "\n".join(blocks)
    return {"kind": "skeleton", "header": header, "blocks": blocks, "symbols": symbols, "full_text": full_text}


def format_standard_outline_section(
    rel_path: str,
    lines: list[str],
    symbols: list[SymbolEntry],
    header_suffix: str = "",
    *,
    uppercase_header: bool = False,
) -> dict[str, Any]:
    tag = "OUTLINE" if uppercase_header else "Outline"
    header = f"## {tag}: {rel_path} ({len(lines)} lines){header_suffix}"
    if not symbols:
        return {"kind": "static", "header": header, "full_text": f"{header}\n(no top-level symbols detected)"}
    body = "\n".join(format_symbol_line(s) for s in symbols)
    return {"kind": "outline", "header": header, "symbols": symbols, "full_text": f"{header}\n{body}"}


def pack_outline_to_budget(
    header: str,
    symbols: list[SymbolEntry],
    char_budget: int,
    byte_budget: int,
) -> tuple[str, bool]:
    """Depth-first-top-level water-fill packing of outline symbols into exact char & UTF-8 byte caps."""
    formatted = [format_symbol_line(s) for s in symbols]
    full = f"{header}\n" + "\n".join(formatted)
    if len(full) <= char_budget and utf8_len(full) <= byte_budget:
        return full, False

    min_depth = min((s.depth for s in symbols), default=0)
    top_idx = [i for i, s in enumerate(symbols) if s.depth == min_depth]
    nested_idx = [i for i, s in enumerate(symbols) if s.depth > min_depth]

    # Try keeping all top-level symbols first, then backfilling nested symbols
    top_text = f"{header}\n" + "\n".join(formatted[i] for i in top_idx)
    nested_ftr = f"\n... (+{len(nested_idx)} nested symbols omitted)" if nested_idx else ""
    if len(top_text) + len(nested_ftr) <= char_budget and utf8_len(top_text) + utf8_len(nested_ftr) <= byte_budget:
        selected = set(top_idx)
        rem_nested = len(nested_idx)
        cur_c = len(top_text)
        cur_b = utf8_len(top_text)
        for idx in nested_idx:
            ln = formatted[idx]
            nxt_ftr = f"\n... (+{rem_nested - 1} nested symbols omitted)" if rem_nested - 1 > 0 else ""
            if cur_c + len(ln) + 1 + len(nxt_ftr) <= char_budget and cur_b + utf8_len(ln) + 1 + utf8_len(nxt_ftr) <= byte_budget:
                selected.add(idx)
                cur_c += len(ln) + 1
                cur_b += utf8_len(ln) + 1
                rem_nested -= 1
            else:
                break
        ordered = [formatted[i] for i in sorted(selected)]
        ftr = f"\n... (+{rem_nested} nested symbols omitted)" if rem_nested > 0 else ""
        return f"{header}\n" + "\n".join(ordered) + ftr, rem_nested > 0

    # Otherwise fit as many top-level symbols as possible with exact Lmin-Lmax omission range
    picked: list[str] = []
    cur_c = len(header)
    cur_b = utf8_len(header)
    for k, idx in enumerate(top_idx):
        ln = formatted[idx]
        omitted = len(top_idx) - (k + 1)
        if omitted > 0:
            min_s = min(symbols[j].start_line for j in top_idx[k + 1 :])
            max_e = max(symbols[j].end_line for j in top_idx[k + 1 :])
            ftr = f"\n... (+{omitted} more in L{min_s}-L{max_e} omitted)"
        else:
            ftr = ""
        if cur_c + len(ln) + 1 + len(ftr) <= char_budget and cur_b + utf8_len(ln) + 1 + utf8_len(ftr) <= byte_budget:
            picked.append(ln)
            cur_c += len(ln) + 1
            cur_b += utf8_len(ln) + 1
        else:
            break
    omitted_final = len(top_idx) - len(picked)
    if omitted_final > 0:
        min_s = min(symbols[j].start_line for j in top_idx[len(picked) :])
        max_e = max(symbols[j].end_line for j in top_idx[len(picked) :])
        ftr = f"\n... (+{omitted_final} more top-level symbols in L{min_s}-L{max_e} omitted; use batch_search or read_file)"
        if cur_c + len(ftr) > char_budget or cur_b + utf8_len(ftr) > byte_budget:
            ftr = f"\n... (+{omitted_final} L{min_s}-L{max_e})"
        body = ("\n" + "\n".join(picked)) if picked else ""
        return f"{header}{body}{ftr}", True
    return f"{header}\n" + "\n".join(picked), bool(nested_idx)


def pack_skeleton_to_budget(
    header: str,
    blocks: list[str],
    char_budget: int,
    byte_budget: int,
) -> tuple[str, bool]:
    full = f"{header}\n" + "\n".join(blocks)
    if len(full) <= char_budget and utf8_len(full) <= byte_budget:
        return full, False
    picked: list[str] = []
    cur_c = len(header)
    cur_b = utf8_len(header)
    for idx, blk in enumerate(blocks):
        rem = len(blocks) - (idx + 1)
        ftr = f"\n... (+{rem} more skeleton blocks omitted)" if rem > 0 else ""
        if cur_c + len(blk) + 1 + len(ftr) <= char_budget and cur_b + utf8_len(blk) + 1 + utf8_len(ftr) <= byte_budget:
            picked.append(blk)
            cur_c += len(blk) + 1
            cur_b += utf8_len(blk) + 1
        else:
            break
    omitted = len(blocks) - len(picked)
    ftr = f"\n... (+{omitted} more skeleton blocks omitted)" if omitted > 0 else ""
    body = ("\n" + "\n".join(picked)) if picked else ""
    return f"{header}{body}{ftr}", omitted > 0
