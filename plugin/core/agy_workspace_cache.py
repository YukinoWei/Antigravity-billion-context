"""Workspace outline LRU cache, bounded file-index cache, and ENOENT path suggestions.

Clean-room pure Python 3.12 stdlib port of `INK-Q/agy-fast` v0.4.1:
  - `src/utils/workspace-cache.ts`: stat-fingerprinted LRU outline cache (256 entries)
    shared across `quick_outline`, `read_slices`, `batch_search(enclosing=True)`, and
    read-quota skeleton guard; plus 5s TTL workspace file index cache invalidated on writes.
  - `src/utils/path-suggest.ts`: 2-tier ENOENT `(did you mean: ...?)` suggestions with
    bounded edit distance, sibling fast-path, fail-closed ancestor checks, case-variant
    deduplication, and deterministic UTF-16 code-unit sorting.
"""

from __future__ import annotations

import os
import re
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

from core.agy_outliners import SymbolEntry
from core.agy_utils import DEFAULT_IGNORE_DIRS, to_posix_path

OUTLINE_CACHE_MAX_ENTRIES = 256
FILE_INDEX_CACHE_MAX_WORKSPACES = 4
FILE_INDEX_CACHE_TTL_SEC = 5.0
FILE_INDEX_MAX_FILES = 15_000
FILE_INDEX_MAX_DIRS = 2_000
DEFAULT_MAX_SUGGESTIONS = 3

_CACHE_LOCK = threading.Lock()
_OUTLINE_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_FILE_INDEX_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_FILE_INDEX_GENERATION = 0


def utf16_sort_key(text: str) -> bytes:
    """Deterministic UTF-16BE code-unit sort key matching JS UTF-16 code-unit order across locales."""
    return text.encode("utf-16-be", errors="surrogatepass")


def _norm_cache_path(p: str | Path) -> str:
    resolved = os.path.abspath(str(p))
    return resolved.lower() if sys.platform == "win32" else resolved


def _norm_invalidation_path(p: str | Path) -> str:
    resolved = os.path.abspath(str(p))
    return resolved.lower() if sys.platform in ("win32", "darwin") else resolved


def _stat_fingerprint(st: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        int(st.st_mtime_ns),
        int(st.st_ctime_ns),
        int(st.st_size),
        int(getattr(st, "st_ino", 0) or 0),
        int(getattr(st, "st_dev", 0) or 0),
    )


def _stat_matches(st: os.stat_result, fp: tuple[int, int, int, int, int]) -> bool:
    m, c, sz, ino, dev = fp
    if int(st.st_mtime_ns) != m or int(st.st_ctime_ns) != c or int(st.st_size) != sz:
        return False
    if ino != 0 and int(getattr(st, "st_ino", 0) or 0) != ino:
        return False
    if dev != 0 and int(getattr(st, "st_dev", 0) or 0) != dev:
        return False
    return True


def is_stable_outline_read(abs_path: Path, before_stat: os.stat_result, bytes_read: int) -> bool:
    """Verify the file did not mutate mid-read before trusting/caching its outline."""
    if bytes_read != int(before_stat.st_size):
        return False
    try:
        after = abs_path.stat()
    except OSError:
        return False
    return abs_path.is_file() and _stat_matches(after, _stat_fingerprint(before_stat))


def get_cached_outline(abs_path: str | Path, st: os.stat_result) -> dict[str, Any] | None:
    key = _norm_cache_path(abs_path)
    with _CACHE_LOCK:
        entry = _OUTLINE_CACHE.get(key)
        if entry is None:
            return None
        if not _stat_matches(st, entry["fp"]):
            _OUTLINE_CACHE.pop(key, None)
            return None
        _OUTLINE_CACHE.move_to_end(key)
        return entry


def set_cached_outline(
    abs_path: str | Path,
    st: os.stat_result,
    *,
    line_count: int,
    encoding: str,
    symbols: list[SymbolEntry],
) -> None:
    key = _norm_cache_path(abs_path)
    entry = {
        "fp": _stat_fingerprint(st),
        "line_count": int(line_count),
        "encoding": str(encoding),
        "symbols": list(symbols),
    }
    with _CACHE_LOCK:
        if key in _OUTLINE_CACHE:
            _OUTLINE_CACHE.pop(key, None)
        elif len(_OUTLINE_CACHE) >= OUTLINE_CACHE_MAX_ENTRIES:
            _OUTLINE_CACHE.popitem(last=False)
        _OUTLINE_CACHE[key] = entry


def invalidate_cached_outline(abs_path: str | Path) -> None:
    key = _norm_cache_path(abs_path)
    with _CACHE_LOCK:
        _OUTLINE_CACHE.pop(key, None)
        if sys.platform == "darwin":
            low = key.lower()
            for k in [ck for ck in _OUTLINE_CACHE if ck.lower() == low]:
                _OUTLINE_CACHE.pop(k, None)


def _is_path_under_root(norm_target: str, norm_root: str) -> bool:
    if norm_target == norm_root:
        return True
    sep = os.sep
    prefix = norm_root if norm_root.endswith(sep) else norm_root + sep
    return norm_target.startswith(prefix)


def invalidate_workspace_file_index_for_path(abs_path: str | Path) -> None:
    global _FILE_INDEX_GENERATION
    norm_target = _norm_invalidation_path(abs_path)
    with _CACHE_LOCK:
        _FILE_INDEX_GENERATION += 1
        to_del: list[str] = []
        for k, entry in _FILE_INDEX_CACHE.items():
            nr = _norm_invalidation_path(entry["root_dir"])
            nrr = _norm_invalidation_path(entry["real_root_dir"]) if entry.get("real_root_dir") else None
            if _is_path_under_root(norm_target, nr) or (nrr and _is_path_under_root(norm_target, nrr)):
                to_del.append(k)
        for k in to_del:
            _FILE_INDEX_CACHE.pop(k, None)


def invalidate_caches_after_write(written_abs_paths: list[str | Path], created_any: bool) -> None:
    """Hook invoked by `apply_edits` immediately after committing writes to disk."""
    ignore_names = {".gitignore", ".ignore", ".rgignore"}
    for p in written_abs_paths:
        invalidate_cached_outline(p)
        if created_any or Path(p).name in ignore_names:
            invalidate_workspace_file_index_for_path(p)


def clear_all_workspace_caches() -> None:
    """Reset in-memory caches (primarily for deterministic unit tests)."""
    global _FILE_INDEX_GENERATION
    with _CACHE_LOCK:
        _OUTLINE_CACHE.clear()
        _FILE_INDEX_CACHE.clear()
        _FILE_INDEX_GENERATION += 1


def _file_index_key(root_dir: str, include_hidden: bool, respect_gitignore: bool) -> str:
    return f"{_norm_cache_path(root_dir)}\0{1 if include_hidden else 0}\0{1 if respect_gitignore else 0}"


def get_or_build_workspace_file_index(
    root_dir: str | Path,
    *,
    include_hidden: bool = False,
    respect_gitignore: bool = False,
    max_files: int = 4_000,
    max_dirs: int = 600,
    timeout_sec: float = 0.08,
    ttl_sec: float = FILE_INDEX_CACHE_TTL_SEC,
) -> dict[str, Any]:
    """Return cached POSIX relative file list within TTL, or run a bounded walk."""
    resolved_root = os.path.abspath(str(root_dir))
    key = _file_index_key(resolved_root, include_hidden, respect_gitignore)
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _FILE_INDEX_CACHE.get(key)
        if cached is not None:
            if (now - cached["created_at"]) <= ttl_sec:
                _FILE_INDEX_CACHE.move_to_end(key)
                return cached
            _FILE_INDEX_CACHE.pop(key, None)
        start_gen = _FILE_INDEX_GENERATION

    root_p = Path(resolved_root)
    if not root_p.is_dir():
        return {
            "root_dir": resolved_root,
            "real_root_dir": resolved_root,
            "include_hidden": include_hidden,
            "respect_gitignore": respect_gitignore,
            "files": [],
            "truncated": False,
            "created_at": time.monotonic(),
        }

    try:
        real_root = os.path.realpath(resolved_root)
    except OSError:
        real_root = resolved_root

    from core.agy_gitignore import is_gitignored, load_dir_ignore_rules, load_root_ignore_rules

    files: list[str] = []
    dirs_scanned = 0
    truncated = False
    deadline = time.monotonic() + max(0.02, float(timeout_sec))
    cap_files = min(max_files, FILE_INDEX_MAX_FILES)
    cap_dirs = min(max_dirs, FILE_INDEX_MAX_DIRS)

    init_rules = load_root_ignore_rules(root_p) if respect_gitignore else []
    stack: list[tuple[Path, str, list[Any]]] = [(root_p, "", init_rules)]
    while stack:
        if time.monotonic() >= deadline or dirs_scanned >= cap_dirs or len(files) >= cap_files:
            truncated = True
            break
        cur_dir, rel_prefix, cur_rules = stack.pop()
        dirs_scanned += 1
        eff_rules = cur_rules
        if respect_gitignore and rel_prefix:
            extra = load_dir_ignore_rules(cur_dir, rel_prefix)
            if extra:
                eff_rules = [*cur_rules, *extra]
        try:
            entries = list(os.scandir(cur_dir))
        except OSError:
            continue
        entries.sort(key=lambda e: utf16_sort_key(e.name))
        subdirs: list[tuple[Path, str, list[Any]]] = []
        for ent in entries:
            name = ent.name
            if name == ".git":
                continue
            if not include_hidden and name.startswith(".") and name != ".agents":
                continue
            rel = f"{rel_prefix}/{name}" if rel_prefix else name
            try:
                is_sym = ent.is_symlink()
                is_d = ent.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_d:
                if name in DEFAULT_IGNORE_DIRS or name.lower() in DEFAULT_IGNORE_DIRS or is_sym:
                    continue
                if respect_gitignore and is_gitignored(rel, True, eff_rules):
                    continue
                subdirs.append((Path(ent.path), rel, eff_rules))
            else:
                if is_sym:
                    try:
                        if not Path(ent.path).exists():
                            continue
                    except OSError:
                        continue
                if respect_gitignore and is_gitignored(rel, False, eff_rules):
                    continue
                files.append(rel)
                if len(files) >= cap_files:
                    truncated = True
                    break
        for sd in reversed(subdirs):
            stack.append(sd)

    entry = {
        "root_dir": resolved_root,
        "real_root_dir": real_root,
        "include_hidden": include_hidden,
        "respect_gitignore": respect_gitignore,
        "files": files,
        "truncated": truncated,
        "created_at": time.monotonic(),
    }
    if not truncated:
        with _CACHE_LOCK:
            if _FILE_INDEX_GENERATION == start_gen:
                if key in _FILE_INDEX_CACHE:
                    _FILE_INDEX_CACHE.pop(key, None)
                elif len(_FILE_INDEX_CACHE) >= FILE_INDEX_CACHE_MAX_WORKSPACES:
                    _FILE_INDEX_CACHE.popitem(last=False)
                _FILE_INDEX_CACHE[key] = entry
    return entry


# ---------------------------------------------------------------------------
# ENOENT Path Suggestions (`src/utils/path-suggest.ts` parity)
# ---------------------------------------------------------------------------

def is_enoent_error(exc: BaseException) -> bool:
    if isinstance(exc, FileNotFoundError):
        return True
    err_no = getattr(exc, "errno", None)
    return err_no in (2,)  # POSIX & Windows ENOENT


def _norm_path_key(p: str) -> str:
    return p.lower()


def _strip_ext(name: str) -> str:
    dot = name.rfind(".")
    return name[:dot] if dot > 0 else name


def _ext_of(name: str) -> str:
    dot = name.rfind(".")
    return name[dot:].lower() if dot > 0 else ""


def _split_ident_tokens(name: str) -> list[str]:
    stem = _strip_ext(name)
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", stem)
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", spaced)
    return [t for t in re.split(r"[^a-zA-Z0-9]+", spaced.lower()) if t]


def bounded_edit_distance(a: str, b: str, max_dist: int) -> int:
    """Banded Damerau-Levenshtein edit distance returning `max_dist + 1` on early exit."""
    la, lb = len(a), len(b)
    if abs(la - lb) > max_dist:
        return max_dist + 1
    if a == b:
        return 0
    if la == 0:
        return lb
    if lb == 0:
        return la
    inf = max_dist + 2
    prev2 = [inf] * (lb + 1)
    prev1 = list(range(lb + 1))
    curr = [inf] * (lb + 1)
    for i in range(1, la + 1):
        curr[0] = i
        lo = max(1, i - max_dist)
        hi = min(lb, i + max_dist)
        if lo > 1:
            curr[lo - 1] = inf
        row_min = curr[0] if lo == 1 else inf
        ai = a[i - 1]
        for j in range(lo, hi + 1):
            cost = 0 if ai == b[j - 1] else 1
            best = min(prev1[j] + 1, curr[j - 1] + 1, prev1[j - 1] + cost)
            if i > 1 and j > 1 and ai == b[j - 2] and a[i - 2] == b[j - 1]:
                best = min(best, prev2[j - 2] + 1)
            curr[j] = best
            if best < row_min:
                row_min = best
        if hi < lb:
            curr[hi + 1] = inf
        if row_min > max_dist:
            return max_dist + 1
        prev2, prev1, curr = prev1, curr, [inf] * (lb + 1)
    return prev1[lb]


def _score_basename_similarity(query_base: str, cand_base: str) -> int:
    ql = query_base.lower()
    cl = cand_base.lower()
    if ql == cl:
        return 2000
    q_stem = _strip_ext(ql)
    c_stem = _strip_ext(cl)
    q_ext = _ext_of(ql)
    c_ext = _ext_of(cl)
    same_ext = bool(q_ext) and q_ext == c_ext
    if q_stem and q_stem == c_stem:
        return 1750 if same_ext else 1550
    max_d = 1 if min(len(ql), len(cl)) <= 4 else (2 if min(len(ql), len(cl)) <= 9 else 3)
    d_full = bounded_edit_distance(ql, cl, max_d)
    if d_full <= max_d:
        return 1500 - d_full * 220 + (120 if same_ext else 0)
    if q_stem and c_stem:
        max_sd = 1 if min(len(q_stem), len(c_stem)) <= 4 else 2
        d_stem = bounded_edit_distance(q_stem, c_stem, max_sd)
        if d_stem <= max_sd:
            return 1320 - d_stem * 210 + (120 if same_ext else 0)
    if len(q_stem) >= 3 and (q_stem in c_stem or c_stem in q_stem):
        diff = abs(len(q_stem) - len(c_stem))
        if diff <= 14:
            return 1020 - diff * 25 + (100 if same_ext else 0)
    qt = set(_split_ident_tokens(query_base))
    ct = set(_split_ident_tokens(cand_base))
    if qt and ct:
        inter = len(qt & ct)
        if inter > 0:
            union = len(qt | ct)
            ratio = inter / union
            if ratio >= 0.45:
                return int(760 + ratio * 420) + (90 if same_ext else 0)
    return -1


def _score_full_path_candidate(query_rel: str, query_base: str, cand_rel: str) -> int:
    cand_base = cand_rel.rsplit("/", 1)[-1]
    base_score = _score_basename_similarity(query_base, cand_base)
    if base_score < 0:
        return -1
    q_dir = query_rel.rsplit("/", 1)[0].lower() if "/" in query_rel else ""
    c_dir = cand_rel.rsplit("/", 1)[0].lower() if "/" in cand_rel else ""
    bonus = 0
    if q_dir == c_dir:
        bonus = 240
    elif q_dir and c_dir:
        q_segs = set(q_dir.split("/"))
        c_segs = set(c_dir.split("/"))
        overlap = len(q_segs & c_segs)
        if overlap > 0:
            bonus = min(180, overlap * 60)
    return base_score + bonus


def _is_git_internal_rel(rel_posix: str) -> bool:
    low = rel_posix.lower()
    return low == ".git" or low.startswith(".git/") or "/.git/" in low or low.endswith("/.git")


def _is_same_or_within(root_abs: str, cand_abs: str) -> bool:
    r = _norm_invalidation_path(root_abs)
    c = _norm_invalidation_path(cand_abs)
    return _is_path_under_root(c, r)


def _resolve_nearest_ancestor_realpath(start_dir: Path, resolved_cwd: Path) -> tuple[Path, bool] | None:
    """Walk up from `start_dir` to find nearest existing directory. Fails closed on non-ENOENT errors."""
    cur = start_dir
    exact = True
    for _ in range(64):
        try:
            st = os.lstat(cur)
            if os.path.isdir(cur):
                return Path(os.path.realpath(cur)), exact
            return None
        except FileNotFoundError:
            pass
        except OSError:
            # Fail-closed on EACCES/ENOTDIR/EPERM etc.
            return None
        exact = False
        parent = cur.parent
        if parent == cur:
            break
        if not _is_same_or_within(str(resolved_cwd), str(cur)):
            break
        cur = parent
    return None


def suggest_similar_paths(
    abs_target_path: str | Path,
    base_cwd: str | Path,
    *,
    max_suggestions: int = DEFAULT_MAX_SUGGESTIONS,
    timeout_sec: float = 0.06,
    allow_dirs: bool = False,
) -> list[str]:
    """Find up to `max_suggestions` nearby workspace paths for an ENOENT target."""
    resolved_cwd = Path(os.path.abspath(str(base_cwd)))
    resolved_target = Path(os.path.abspath(str(abs_target_path)))
    if not _is_same_or_within(str(resolved_cwd), str(resolved_target)) or _norm_invalidation_path(resolved_cwd) == _norm_invalidation_path(resolved_target):
        return []
    try:
        rel_posix = to_posix_path(os.path.relpath(str(resolved_target), str(resolved_cwd)))
    except ValueError:
        return []
    if not rel_posix or rel_posix.startswith("..") or _is_git_internal_rel(rel_posix):
        return []
    rel_key = _norm_path_key(rel_posix)
    target_base = resolved_target.name
    if not target_base or target_base in (".", ".."):
        return []
    include_hidden = target_base.startswith(".") or any(
        seg.startswith(".") and seg != ".agents" for seg in rel_posix.split("/")
    )

    try:
        real_cwd = Path(os.path.realpath(resolved_cwd))
    except OSError:
        return []

    parent_dir = resolved_target.parent
    anc = _resolve_nearest_ancestor_realpath(parent_dir, resolved_cwd)
    if anc is None:
        return []
    real_anc, exact_parent = anc
    if not _is_same_or_within(str(real_cwd), str(real_anc)):
        return []

    # Tier 1: Fast sibling scan
    tier1: list[tuple[str, int]] = []
    if exact_parent:
        try:
            raw_parent_rel = to_posix_path(os.path.relpath(str(parent_dir), str(resolved_cwd)))
            if raw_parent_rel == ".":
                raw_parent_rel = ""
            real_parent_rel = (
                to_posix_path(os.path.relpath(str(real_anc), str(real_cwd)))
                if _is_same_or_within(str(real_cwd), str(real_anc))
                else raw_parent_rel
            )
            if real_parent_rel == ".":
                real_parent_rel = ""
            parent_rel = real_parent_rel if _norm_path_key(raw_parent_rel) == _norm_path_key(real_parent_rel) else raw_parent_rel
            with os.scandir(real_anc) as it:
                for ent in it:
                    if ent.name.lower() == ".git":
                        continue
                    if not include_hidden and ent.name.startswith(".") and ent.name != ".agents":
                        continue
                    rel_cand = f"{parent_rel}/{ent.name}" if parent_rel else ent.name
                    if _norm_path_key(rel_cand) == rel_key or _is_git_internal_rel(rel_cand):
                        continue
                    try:
                        if ent.is_symlink():
                            real_e = os.path.realpath(ent.path)
                            if not _is_same_or_within(str(real_cwd), real_e):
                                continue
                            if os.path.isdir(real_e) and not allow_dirs:
                                continue
                            if not (os.path.isfile(real_e) or (allow_dirs and os.path.isdir(real_e))):
                                continue
                        elif ent.is_dir(follow_symlinks=False):
                            if not allow_dirs or ent.name in DEFAULT_IGNORE_DIRS:
                                continue
                        elif not ent.is_file(follow_symlinks=False):
                            continue
                    except OSError:
                        continue
                    sc = _score_basename_similarity(target_base, ent.name)
                    if sc >= 0:
                        tier1.append((rel_cand, sc + 220))
        except OSError:
            pass

    if tier1:
        tier1.sort(key=lambda x: (-x[1], len(x[0]), utf16_sort_key(x[0])))
        if tier1[0][1] >= 1650:
            # Deduplicate case variants
            seen_k: set[str] = set()
            res1: list[str] = []
            for p_cand, _ in tier1:
                k = _norm_path_key(p_cand)
                if k not in seen_k:
                    seen_k.add(k)
                    res1.append(p_cand)
                    if len(res1) >= max_suggestions:
                        break
            return res1

    # Tier 2: Cached workspace file index fallback
    idx = get_or_build_workspace_file_index(
        resolved_cwd,
        include_hidden=include_hidden,
        max_files=4_000,
        max_dirs=600,
        timeout_sec=timeout_sec,
    )
    merged: dict[str, tuple[str, int]] = {}
    for p_cand, sc in tier1:
        k = _norm_path_key(p_cand)
        if k not in merged or sc > merged[k][1]:
            merged[k] = (p_cand, sc)

    seen_dirs: set[str] | None = set() if allow_dirs else None
    for file_rel in idx["files"]:
        fk = _norm_path_key(file_rel)
        if fk == rel_key or _is_git_internal_rel(file_rel):
            continue
        sc = _score_full_path_candidate(rel_posix, target_base, file_rel)
        if sc >= 0:
            prev = merged.get(fk)
            if prev is None or sc > prev[1]:
                merged[fk] = (file_rel, sc)
            elif prev[0] != file_rel and prev[0].lower() == file_rel.lower():
                merged[fk] = (file_rel, prev[1])
        if seen_dirs is not None:
            cur = file_rel
            while "/" in cur:
                cur = cur.rsplit("/", 1)[0]
                ck = _norm_path_key(cur)
                if ck in seen_dirs:
                    break
                seen_dirs.add(ck)
                if ck == rel_key or _is_git_internal_rel(cur):
                    continue
                dsc = _score_full_path_candidate(rel_posix, target_base, cur)
                if dsc >= 0:
                    prev = merged.get(ck)
                    if prev is None or dsc > prev[1]:
                        merged[ck] = (cur, dsc)
                    elif prev[0] != cur and prev[0].lower() == cur.lower():
                        merged[ck] = (cur, prev[1])

    if not merged:
        return []
    ranked = sorted(
        merged.values(),
        key=lambda x: (-x[1], len(x[0]), utf16_sort_key(x[0])),
    )
    return [p for p, _ in ranked[:max_suggestions]]


def format_did_you_mean_suffix(
    abs_target_path: str | Path,
    base_cwd: str | Path,
    *,
    max_suggestions: int = DEFAULT_MAX_SUGGESTIONS,
    allow_dirs: bool = False,
) -> str:
    try:
        sugs = suggest_similar_paths(
            abs_target_path,
            base_cwd,
            max_suggestions=max_suggestions,
            allow_dirs=allow_dirs,
        )
        if not sugs:
            return ""
        return f" (did you mean: {', '.join(sugs)}?)"
    except Exception:
        return ""
