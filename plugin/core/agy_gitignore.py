"""Linear-time wildmatch `.gitignore` / `.ignore` / `.rgignore` engine.

Clean-room pure Python 3.12 stdlib port of `INK-Q/agy-fast` v0.4.1 `src/utils/gitignore.ts`:
  - Supports `.gitignore` (priority 0), `.ignore` (priority 1), `.rgignore` (priority 2)
  - Linear non-backtracking wildmatch (`*`, `?`, `[a-z]`, `[!a-z]`, `**`, leading `/`, trailing `/`, `!` negation)
  - Bounded file/rule/pattern caps to prevent DoS on pathological repositories
  - Shared by `walk_workspace_files`, `batch_search`, and `SessionStart` workspace snapshots
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

MAX_IGNORE_FILE_BYTES = 256 * 1024
MAX_IGNORE_PATTERN_LENGTH = 1024
MAX_IGNORE_RULES_PER_FILE = 4096

IGNORE_FILENAMES: tuple[str, ...] = (".gitignore", ".ignore", ".rgignore")


def ignore_priority_for_filename(filename: str) -> int:
    if filename == ".rgignore":
        return 2
    if filename == ".ignore":
        return 1
    return 0


@dataclass(frozen=True)
class CharClass:
    negated: bool
    chars: frozenset[str]
    ranges: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class SegToken:
    kind: str  # "star" | "any" | "lit" | "class"
    lit: str = ""
    char_class: CharClass | None = None


@dataclass(frozen=True)
class PatternSegment:
    is_globstar: bool
    tokens: tuple[SegToken, ...] = ()


@dataclass(frozen=True)
class GitignoreRule:
    base_dir_posix: str
    negated: bool
    dir_only: bool
    anchored: bool
    priority: int
    segments: tuple[PatternSegment, ...]


def _strip_unescaped_trailing_spaces(line: str) -> str:
    end = len(line)
    while end > 0 and line[end - 1] in (" ", "\t"):
        bs = 0
        j = end - 2
        while j >= 0 and line[j] == "\\":
            bs += 1
            j -= 1
        if bs % 2 == 1:
            break
        end -= 1
    return line[:end]


def _strip_unescaped_trailing_slashes(pat: str) -> tuple[str, bool]:
    end = len(pat)
    while end > 0 and pat[end - 1] == "/":
        bs = 0
        j = end - 2
        while j >= 0 and pat[j] == "\\":
            bs += 1
            j -= 1
        if bs % 2 == 1:
            break
        end -= 1
    return pat[:end], end < len(pat)


def _split_pattern_segments(pat: str) -> list[str]:
    segs: list[str] = []
    cur: list[str] = []
    in_class = False
    i = 0
    n = len(pat)
    while i < n:
        ch = pat[i]
        if ch == "\\" and i + 1 < n:
            cur.append(ch)
            cur.append(pat[i + 1])
            i += 2
            continue
        if in_class:
            cur.append(ch)
            if ch == "]":
                in_class = False
            i += 1
            continue
        if ch == "[":
            in_class = True
            cur.append(ch)
            i += 1
            if i < n and pat[i] in ("!", "^"):
                cur.append(pat[i])
                i += 1
            if i < n and pat[i] == "]":
                cur.append(pat[i])
                i += 1
            continue
        if ch == "/":
            segs.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    segs.append("".join(cur))
    return segs


def _find_closing_bracket(seg: str, open_idx: int) -> int:
    n = len(seg)
    i = open_idx + 1
    if i < n and seg[i] in ("!", "^"):
        i += 1
    if i < n and seg[i] == "]":
        i += 1
    while i < n:
        ch = seg[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "]":
            return i
        i += 1
    return -1


def _parse_char_class(seg: str, open_idx: int, close_idx: int) -> CharClass:
    i = open_idx + 1
    negated = False
    if i < close_idx and seg[i] in ("!", "^"):
        negated = True
        i += 1
    chars: set[str] = set()
    ranges: list[tuple[int, int]] = []
    while i < close_idx:
        if seg[i] == "\\" and i + 1 < close_idx:
            ch = seg[i + 1]
            i += 2
        else:
            ch = seg[i]
            i += 1
        if i + 1 < close_idx and seg[i] == "-":
            i += 1
            if seg[i] == "\\" and i + 1 < close_idx:
                end_ch = seg[i + 1]
                i += 2
            else:
                end_ch = seg[i]
                i += 1
            lo, hi = ord(ch), ord(end_ch)
            if lo <= hi:
                ranges.append((lo, hi))
            else:
                chars.add(ch)
                chars.add("-")
                chars.add(end_ch)
        else:
            chars.add(ch)
    return CharClass(negated=negated, chars=frozenset(chars), ranges=tuple(ranges))


def _tokenize_segment(seg: str) -> tuple[SegToken, ...]:
    tokens: list[SegToken] = []
    i = 0
    n = len(seg)
    while i < n:
        ch = seg[i]
        if ch == "\\" and i + 1 < n:
            tokens.append(SegToken("lit", lit=seg[i + 1]))
            i += 2
            continue
        if ch == "*":
            if not tokens or tokens[-1].kind != "star":
                tokens.append(SegToken("star"))
            i += 1
            continue
        if ch == "?":
            tokens.append(SegToken("any"))
            i += 1
            continue
        if ch == "[":
            close_idx = _find_closing_bracket(seg, i)
            if close_idx != -1:
                tokens.append(SegToken("class", char_class=_parse_char_class(seg, i, close_idx)))
                i = close_idx + 1
                continue
        tokens.append(SegToken("lit", lit=ch))
        i += 1
    return tuple(tokens)


def _match_single(tok: SegToken, ch: str) -> bool:
    if tok.kind == "any":
        return True
    if tok.kind == "lit":
        return ch == tok.lit
    if tok.kind == "class" and tok.char_class is not None:
        cc = tok.char_class
        code = ord(ch)
        hit = ch in cc.chars or any(lo <= code <= hi for lo, hi in cc.ranges)
        return (not hit) if cc.negated else hit
    return False


def _match_segment(tokens: tuple[SegToken, ...], text: str) -> bool:
    """Two-pointer linear wildmatch (O(M+N), zero exponential backtracking)."""
    ti = 0
    si = 0
    star_ti = -1
    star_si = -1
    tn = len(tokens)
    sn = len(text)
    while si < sn:
        if ti < tn and tokens[ti].kind == "star":
            star_ti = ti
            star_si = si
            ti += 1
        elif ti < tn and _match_single(tokens[ti], text[si]):
            ti += 1
            si += 1
        elif star_ti != -1:
            star_si += 1
            si = star_si
            ti = star_ti + 1
        else:
            return False
    while ti < tn and tokens[ti].kind == "star":
        ti += 1
    return ti == tn


def _match_segments(pat_segs: tuple[PatternSegment, ...], path_segs: Sequence[str]) -> bool:
    """Linear wildmatch over path segments supporting `**` globstar."""
    pi = 0
    si = 0
    star_pi = -1
    star_si = -1
    pn = len(pat_segs)
    sn = len(path_segs)
    while si < sn:
        if pi < pn and pat_segs[pi].is_globstar:
            star_pi = pi
            star_si = si
            pi += 1
        elif pi < pn and _match_segment(pat_segs[pi].tokens, path_segs[si]):
            pi += 1
            si += 1
        elif star_pi != -1:
            star_si += 1
            si = star_si
            pi = star_pi + 1
        else:
            return False
    while pi < pn and pat_segs[pi].is_globstar:
        pi += 1
    return pi == pn


def parse_gitignore_rules(
    content: str,
    base_dir_posix: str = "",
    *,
    priority: int = 0,
    max_rules: int = MAX_IGNORE_RULES_PER_FILE,
) -> list[GitignoreRule]:
    """Parse `.gitignore`/`.ignore`/`.rgignore` content into compiled linear-time rules."""
    if content.startswith("\ufeff"):
        content = content[1:]
    norm_base = base_dir_posix.strip("/")
    rules: list[GitignoreRule] = []
    for raw_line in content.splitlines():
        if len(rules) >= max_rules:
            break
        line = _strip_unescaped_trailing_spaces(raw_line.rstrip("\r"))
        if not line:
            continue
        if line.startswith("#"):
            continue
        negated = False
        if line.startswith("!"):
            negated = True
            line = line[1:]
        elif line.startswith(r"\#") or line.startswith(r"\!"):
            line = line[1:]
        if not line or len(line) > MAX_IGNORE_PATTERN_LENGTH:
            continue
        line, dir_only = _strip_unescaped_trailing_slashes(line)
        if not line:
            continue
        leading_slash = line.startswith("/")
        if leading_slash:
            line = line.lstrip("/")
        if not line:
            continue
        raw_segs = [s for s in _split_pattern_segments(line) if s != ""]
        if not raw_segs:
            continue
        anchored = leading_slash or len(raw_segs) > 1
        compiled: list[PatternSegment] = []
        for s in raw_segs:
            if s == "**":
                if not compiled or not compiled[-1].is_globstar:
                    compiled.append(PatternSegment(is_globstar=True))
            else:
                compiled.append(PatternSegment(is_globstar=False, tokens=_tokenize_segment(s)))
        rules.append(
            GitignoreRule(
                base_dir_posix=norm_base,
                negated=negated,
                dir_only=dir_only,
                anchored=anchored,
                priority=priority,
                segments=tuple(compiled),
            )
        )
    return rules


def load_dir_ignore_rules(dir_path: Path, rel_dir_posix: str) -> list[GitignoreRule]:
    """Load `.gitignore`, `.ignore`, `.rgignore` from `dir_path` in ascending priority order."""
    out: list[GitignoreRule] = []
    for fname in IGNORE_FILENAMES:
        fp = dir_path / fname
        try:
            st = fp.stat()
            if not fp.is_file() or st.st_size <= 0 or st.st_size > MAX_IGNORE_FILE_BYTES:
                continue
            raw = fp.read_text(encoding="utf-8", errors="replace")
            out.extend(
                parse_gitignore_rules(
                    raw,
                    base_dir_posix=rel_dir_posix,
                    priority=ignore_priority_for_filename(fname),
                )
            )
        except OSError:
            continue
    return out


def _rule_matches_rel(rule: GitignoreRule, rel_posix: str, is_dir: bool) -> bool:
    if rule.dir_only and not is_dir:
        return False
    if rule.base_dir_posix:
        prefix = rule.base_dir_posix + "/"
        if not rel_posix.startswith(prefix):
            return False
        sub_rel = rel_posix[len(prefix) :]
    else:
        sub_rel = rel_posix
    if not sub_rel:
        return False
    path_segs = sub_rel.split("/")
    if not rule.anchored and len(rule.segments) == 1 and not rule.segments[0].is_globstar:
        return _match_segment(rule.segments[0].tokens, path_segs[-1])
    return _match_segments(rule.segments, path_segs)


def _eval_single_path(norm: str, is_dir: bool, rules: Sequence[GitignoreRule]) -> bool:
    ignored = False
    winning_priority = -1
    for rule in rules:
        if rule.priority < winning_priority:
            continue
        if _rule_matches_rel(rule, norm, is_dir):
            if rule.priority > winning_priority:
                winning_priority = rule.priority
            ignored = not rule.negated
    return ignored


def is_gitignored(
    rel_posix: str,
    is_dir: bool,
    rules: Sequence[GitignoreRule],
) -> bool:
    """Evaluate compiled gitignore/ignore/rgignore rules (ancestor dirs + target, higher priority wins)."""
    if not rules:
        return False
    norm = rel_posix.strip("/")
    if not norm:
        return False
    # Git semantics: if any ancestor directory is ignored, everything beneath it is ignored
    parts = norm.split("/")
    for i in range(1, len(parts)):
        anc = "/".join(parts[:i])
        if _eval_single_path(anc, True, rules):
            return True
    return _eval_single_path(norm, is_dir, rules)


def load_root_ignore_rules(root: Path) -> list[GitignoreRule]:
    """Load root-level `.gitignore`, `.ignore`, `.rgignore` plus `.git/info/exclude` if present."""
    rules: list[GitignoreRule] = []
    # 1. `.git/info/exclude` (lowest precedence, priority 0)
    dot_git = root / ".git"
    git_dir: Path | None = None
    try:
        if dot_git.is_dir():
            git_dir = dot_git
        elif dot_git.is_file():
            raw = dot_git.read_text(encoding="utf-8", errors="ignore")
            for ln in raw.splitlines():
                if ln.lower().startswith("gitdir:"):
                    cand = (root / ln.split(":", 1)[1].strip()).resolve()
                    if cand.is_dir():
                        git_dir = cand
                    break
        if git_dir is not None:
            excl = git_dir / "info" / "exclude"
            if excl.is_file() and 0 < excl.stat().st_size <= MAX_IGNORE_FILE_BYTES:
                rules.extend(
                    parse_gitignore_rules(
                        excl.read_text(encoding="utf-8", errors="replace"),
                        base_dir_posix="",
                        priority=0,
                    )
                )
    except OSError:
        pass
    # 2. Root `.gitignore`, `.ignore`, `.rgignore`
    rules.extend(load_dir_ignore_rules(root, ""))
    return rules
