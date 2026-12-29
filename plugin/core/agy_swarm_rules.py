"""Git-safe workspace `GEMINI.md` Swarm Worker CLI rules auto-injection.

Clean-room pure Python 3.12 stdlib port of `INK-Q/agy-fast` v0.4.1 `src/utils/swarm-rules.ts` (#247):
  - Default ON (`--swarm-rules on`, opt out via `bili.py config --swarm-rules off` or
    `BILLION_CONTEXT_SWARM_RULES=off` / `AGY_FAST_SWARM_RULES=off`).
  - Writes a compact marker-fenced block (`<!-- billion-context:swarm-cli:start -->`) into
    `<workspace>/GEMINI.md` so Antigravity `/swarm` workers (where plugins are stripped)
    automatically inherit `--cli` batch acceleration.
  - Hardened safety guards:
      * Skips Antigravity plugin repository roots (`plugin.json`, `.antigravity-plugin/plugin.json`,
        `.gemini-plugin/plugin.json`), `$HOME`, filesystem roots, bare temp dirs, plugin dir, `~/.gemini`.
      * Hardened git flags (`core.fsmonitor=false`, `diff.external=`, `gpg.program=false`) and
        symlink realpath resolution before `git ls-files` check; skips git-tracked `GEMINI.md`.
      * Adds `/GEMINI.md` (with glob metacharacter escaping for nested workspaces) into
        `<gitCommonDir>/info/exclude` BEFORE creating a new `GEMINI.md`; aborts cleanly if unwritable.
      * Refuses symlinks, binary/UTF-16 files, and files exceeding Antigravity's 24,000 B cap.
      * Tracks injected workspaces in `swarm-rules-state.json` and cleanly strips/deletes
        managed blocks & exclude entries on `--swarm-rules off` or `uninstall`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.agy_compat import detect_non_workspace_cwd, get_config_path, read_agy_config
from core.agy_utils import detect_utf16_bom, is_likely_binary, to_posix_path, utf8_len, with_non_interactive_git_env

SWARM_RULES_START_MARKER = "<!-- billion-context:swarm-cli:start -->"
SWARM_RULES_END_MARKER = "<!-- billion-context:swarm-cli:end -->"
SWARM_RULES_EXCLUDE_START = "# billion-context:swarm-cli:start"
SWARM_RULES_EXCLUDE_END = "# billion-context:swarm-cli:end"
SWARM_RULES_STATE_FILENAME = "swarm-rules-state.json"
SWARM_RULES_MAX_TRACKED = 200
ANTIGRAVITY_RULE_CAP_BYTES = 24_000

_PLUGIN_MANIFEST_REL_PATHS = (
    Path("plugin.json"),
    Path(".antigravity-plugin") / "plugin.json",
    Path(".gemini-plugin") / "plugin.json",
)


def parse_swarm_rules_value(raw: Any) -> bool | None:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        v = raw.strip().lower()
        if v in ("1", "true", "on", "yes"):
            return True
        if v in ("0", "false", "off", "no"):
            return False
    return None


def is_swarm_rules_enabled(env: dict[str, str] | None = None) -> bool:
    """Default ON in agy-fast v0.4.1 (#247); respects env vars and persisted `config.json`."""
    e = env if env is not None else dict(os.environ)
    for k in ("BILLION_CONTEXT_SWARM_RULES", "AGY_FAST_SWARM_RULES"):
        parsed = parse_swarm_rules_value(e.get(k))
        if parsed is not None:
            return parsed
    cfg = read_agy_config(e)
    parsed_cfg = parse_swarm_rules_value(cfg.get("swarmRules"))
    if parsed_cfg is not None:
        return parsed_cfg
    return True


def resolve_swarm_rules_state_path(env: dict[str, str] | None = None) -> Path:
    return get_config_path(env).parent / SWARM_RULES_STATE_FILENAME


def resolve_swarm_cli_command(plugin_root: Path) -> str:
    py_exe = "python" if sys.platform == "win32" else "python3"
    pinned = plugin_root / ".python_exe"
    if pinned.is_file():
        try:
            cand = pinned.read_text(encoding="utf-8", errors="ignore").strip()
            if cand and Path(cand).is_file():
                py_exe = f'"{cand}"' if " " in cand else cand
        except OSError:
            pass
    srv = to_posix_path((plugin_root / "server" / "mcp_server.py").resolve())
    return f'{py_exe} "{srv}" --cli'


def render_workspace_swarm_rules_block(cli_cmd: str) -> str:
    return "\n".join(
        [
            SWARM_RULES_START_MARKER,
            "## Billion-Context / agy-fast Worker CLI (only when `billion-context_acp` MCP tools are absent)",
            "If `billion-context_acp` MCP tools are NOT mounted (e.g., `/swarm` workers / subagents), batch multi-op calls via `run_command` instead of serial `rg`/find/multi-`edit_file` turns (keep parallel `read_file` for `<=3` known-small files or known ranges):",
            f'- `{cli_cmd} search --path <dir> --text "foo" --git "status --short"` (per-query modifiers precede each query)',
            f"- `{cli_cmd} outline --skeleton a.py b.ts` (before reading `>800`-line or `>=3` unknown files)",
            f'- `{cli_cmd} slice a.py:1-60 b.ts::Sym` | `{cli_cmd} edit --best-effort --stdin` (omit `startLine`/`endLine` on unique blocks) | `{cli_cmd} check --compact "c1" "c2"`',
            f"If `billion-context_acp` IS mounted, follow plugin rules instead (`{cli_cmd} --help` for full flags).",
            SWARM_RULES_END_MARKER,
        ]
    )


def _detect_eol(text: str | None) -> str:
    return "\r\n" if (text and "\r\n" in text) else "\n"


def _find_marked_span(text: str, start_marker: str, end_marker: str) -> tuple[int, int] | None:
    s = text.find(start_marker)
    if s == -1:
        return None
    e = text.find(end_marker, s + len(start_marker))
    if e == -1:
        return None
    return s, e + len(end_marker)


def upsert_marked_block(
    existing: str | None,
    block: str,
    start_marker: str = SWARM_RULES_START_MARKER,
    end_marker: str = SWARM_RULES_END_MARKER,
) -> tuple[str, bool]:
    eol = _detect_eol(existing)
    norm_block = block.replace("\r\n", "\n").replace("\n", eol)
    if not existing:
        content = f"{norm_block}{eol}"
        return content, (existing != content)
    span = _find_marked_span(existing, start_marker, end_marker)
    if span is not None:
        nxt = f"{existing[:span[0]]}{norm_block}{existing[span[1]:]}"
        return nxt, (nxt != existing)
    if not existing.strip():
        content = f"{norm_block}{eol}"
        return content, (existing != content)
    if existing.endswith(f"{eol}{eol}"):
        sep = ""
    elif existing.endswith(eol):
        sep = eol
    else:
        sep = f"{eol}{eol}"
    content = f"{existing}{sep}{norm_block}{eol}"
    return content, (content != existing)


def strip_marked_block(
    existing: str,
    start_marker: str = SWARM_RULES_START_MARKER,
    end_marker: str = SWARM_RULES_END_MARKER,
) -> tuple[str, bool, bool]:
    span = _find_marked_span(existing, start_marker, end_marker)
    if span is None:
        return existing, False, (not existing.strip())
    eol = _detect_eol(existing)
    before = re.sub(r"(?:\r?\n)+$", "", existing[: span[0]])
    after = re.sub(r"^(?:\r?\n)+", "", existing[span[1] :])
    if before and after:
        content = f"{before}{eol}{eol}{after}"
        if not content.endswith(eol):
            content += eol
    elif before:
        content = f"{before}{eol}"
    elif after:
        content = after if after.endswith(eol) else f"{after}{eol}"
    else:
        content = ""
    return content, True, (not content.strip())


def _is_plugin_repo_root(ws_dir: Path) -> bool:
    for rel in _PLUGIN_MANIFEST_REL_PATHS:
        cand = ws_dir / rel
        try:
            if cand.is_file():
                return True
        except OSError:
            continue
    # Also detect sibling `plugin/plugin.json` (like this monorepo!) so plugin dev repos aren't touched
    try:
        if (ws_dir / "plugin" / "plugin.json").is_file() and (ws_dir / "bili.py").is_file():
            return True
    except OSError:
        pass
    return False


def _is_unsafe_workspace_dir(ws_dir: Path, plugin_root: Path) -> bool:
    if detect_non_workspace_cwd(ws_dir) is not None:
        return True
    try:
        real_ws = Path(os.path.realpath(ws_dir))
    except OSError:
        return True
    try:
        real_plugin = Path(os.path.realpath(plugin_root))
        if real_ws == real_plugin or real_plugin in real_ws.parents or real_ws in real_plugin.parents:
            return True
    except OSError:
        pass
    try:
        tmp_real = Path(os.path.realpath(tempfile.gettempdir()))
        if real_ws == tmp_real:
            return True
    except OSError:
        pass
    try:
        gemini_real = Path(os.path.realpath(Path.home() / ".gemini"))
        if real_ws == gemini_real or gemini_real in real_ws.parents:
            return True
    except OSError:
        pass
    if _is_plugin_repo_root(real_ws):
        return True
    return False


def _escape_gitignore_glob_path(rel_posix: str) -> str:
    """Escape gitignore glob metacharacters in nested workspace path segments."""
    out: list[str] = []
    for ch in rel_posix:
        if ch in ("\\", "*", "?", "[", "]"):
            out.append("\\" + ch)
        else:
            out.append(ch)
    s = "".join(out)
    if s.startswith(("#", "!")):
        s = "\\" + s
    return s


def _resolve_git_repo_info(ws_dir: Path) -> tuple[Path, Path] | None:
    """Return `(real_repo_root, git_common_dir)` or `None` if not inside a git worktree."""
    try:
        cur = Path(os.path.realpath(ws_dir))
    except OSError:
        return None
    for _ in range(32):
        dot_git = cur / ".git"
        try:
            if dot_git.is_dir():
                return cur, dot_git
            if dot_git.is_file():
                raw = dot_git.read_text(encoding="utf-8", errors="ignore").strip()
                m = re.match(r"^gitdir:\s*(.+)$", raw, re.I | re.M)
                if m:
                    gd = (cur / m.group(1).strip()).resolve()
                    commondir_file = gd / "commondir"
                    if commondir_file.is_file():
                        cd = (gd / commondir_file.read_text(encoding="utf-8", errors="ignore").strip()).resolve()
                        return cur, cd
                    return cur, gd
        except OSError:
            pass
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def _is_git_tracked(repo_root: Path, rel_posix: str) -> bool | None:
    """Return True if tracked, False if untracked, None if git check failed/unavailable."""
    git_exe = shutil.which("git")
    if not git_exe:
        return None
    cflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        p = subprocess.run(
            [
                git_exe,
                "--no-optional-locks",
                "-c",
                "core.fsmonitor=false",
                "-c",
                "diff.external=",
                "-c",
                "gpg.program=false",
                "ls-files",
                "--error-unmatch",
                "--",
                rel_posix,
            ],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=1.0,
            check=False,
            env=with_non_interactive_git_env(),
            creationflags=cflags,
        )
        return p.returncode == 0
    except Exception:
        return None


def ensure_git_info_exclude_entry(git_common_dir: Path, pattern: str) -> bool:
    """Insert `pattern` inside managed block in `<gitCommonDir>/info/exclude`."""
    exclude_path = git_common_dir / "info" / "exclude"
    try:
        exclude_path.parent.mkdir(parents=True, exist_ok=True)
        existing = exclude_path.read_text(encoding="utf-8", errors="replace") if exclude_path.is_file() else ""
        span = _find_marked_span(existing, SWARM_RULES_EXCLUDE_START, SWARM_RULES_EXCLUDE_END)
        entries: list[str] = []
        if span is not None:
            inner = existing[span[0] + len(SWARM_RULES_EXCLUDE_START) : span[1] - len(SWARM_RULES_EXCLUDE_END)]
            entries = [ln.strip() for ln in inner.splitlines() if ln.strip()]
        if pattern not in entries:
            entries.append(pattern)
        block = "\n".join([SWARM_RULES_EXCLUDE_START, *entries, SWARM_RULES_EXCLUDE_END])
        updated, changed = upsert_marked_block(existing or None, block, SWARM_RULES_EXCLUDE_START, SWARM_RULES_EXCLUDE_END)
        if changed or not exclude_path.is_file():
            exclude_path.write_text(updated, encoding="utf-8")
        return True
    except OSError:
        return False


def remove_git_info_exclude_entry(git_common_dir: Path, pattern: str) -> bool:
    exclude_path = git_common_dir / "info" / "exclude"
    if not exclude_path.is_file():
        return False
    try:
        existing = exclude_path.read_text(encoding="utf-8", errors="replace")
        span = _find_marked_span(existing, SWARM_RULES_EXCLUDE_START, SWARM_RULES_EXCLUDE_END)
        if span is None:
            return False
        inner = existing[span[0] + len(SWARM_RULES_EXCLUDE_START) : span[1] - len(SWARM_RULES_EXCLUDE_END)]
        entries = [ln.strip() for ln in inner.splitlines() if ln.strip() and ln.strip() != pattern]
        if entries:
            block = "\n".join([SWARM_RULES_EXCLUDE_START, *entries, SWARM_RULES_EXCLUDE_END])
            updated, changed = upsert_marked_block(existing, block, SWARM_RULES_EXCLUDE_START, SWARM_RULES_EXCLUDE_END)
        else:
            updated, changed, _ = strip_marked_block(existing, SWARM_RULES_EXCLUDE_START, SWARM_RULES_EXCLUDE_END)
        if changed:
            exclude_path.write_text(updated, encoding="utf-8")
        return changed
    except OSError:
        return False


def _read_tracked_state(env: dict[str, str] | None = None, *, prune_missing: bool = False) -> list[dict[str, Any]]:
    st_path = resolve_swarm_rules_state_path(env)
    if not st_path.is_file():
        return []
    try:
        data = json.loads(st_path.read_text(encoding="utf-8"))
        entries = data.get("workspaces")
        if not isinstance(entries, list):
            return []
        if prune_missing:
            alive = [x for x in entries if isinstance(x, dict) and Path(str(x.get("workspace") or "")).is_dir()]
            if len(alive) != len(entries):
                _write_tracked_state(alive, env)
            return alive
        return entries
    except Exception:
        return []


def _write_tracked_state(entries: list[dict[str, Any]], env: dict[str, str] | None = None) -> None:
    st_path = resolve_swarm_rules_state_path(env)
    try:
        st_path.parent.mkdir(parents=True, exist_ok=True)
        st_path.write_text(
            json.dumps({"version": 1, "workspaces": entries[-SWARM_RULES_MAX_TRACKED:]}, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError:
        pass


def get_tracked_swarm_workspace_count(env: dict[str, str] | None = None) -> int:
    return len(_read_tracked_state(env, prune_missing=True))


def sync_workspace_swarm_rules(
    workspace_dir: str | Path,
    plugin_root: Path,
    *,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Safely inject/update the marker-fenced Swarm CLI block in `<workspace>/GEMINI.md`."""
    if not is_swarm_rules_enabled(env):
        return {"status": "disabled"}

    ws_path = Path(os.path.abspath(str(workspace_dir)))
    if not ws_path.is_dir() or _is_unsafe_workspace_dir(ws_path, plugin_root):
        return {"status": "skipped_unsafe"}

    try:
        real_ws = Path(os.path.realpath(ws_path))
    except OSError:
        return {"status": "skipped_unsafe"}

    gemini_path = real_ws / "GEMINI.md"
    try:
        if gemini_path.is_symlink():
            return {"status": "skipped_symlink"}
    except OSError:
        return {"status": "skipped_error"}

    existed = gemini_path.exists()
    if existed and not gemini_path.is_file():
        return {"status": "skipped_nonfile"}

    git_info = _resolve_git_repo_info(real_ws)
    exclude_pattern: str | None = None
    git_common_dir: Path | None = None

    if git_info is not None:
        repo_root, git_common_dir = git_info
        try:
            rel_gemini = to_posix_path(gemini_path.relative_to(repo_root))
        except ValueError:
            rel_gemini = "GEMINI.md"
        tracked = _is_git_tracked(repo_root, rel_gemini)
        if tracked is True:
            return {"status": "skipped_git_tracked"}
        exclude_pattern = "/" + _escape_gitignore_glob_path(rel_gemini)

    existing_text: str | None = None
    if existed:
        try:
            raw = gemini_path.read_bytes()
        except OSError:
            return {"status": "skipped_error"}
        if detect_utf16_bom(raw) or is_likely_binary(raw):
            return {"status": "skipped_binary"}
        try:
            existing_text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return {"status": "skipped_encoding"}

    cli_cmd = resolve_swarm_cli_command(plugin_root)
    block = render_workspace_swarm_rules_block(cli_cmd)
    updated, changed = upsert_marked_block(existing_text, block)
    if utf8_len(updated) > ANTIGRAVITY_RULE_CAP_BYTES:
        return {"status": "skipped_rule_cap"}

    # Before creating a brand-new GEMINI.md in a git repo, ensure `.git/info/exclude` hides it
    exclude_added = False
    if not existed and git_common_dir is not None and exclude_pattern is not None:
        if not ensure_git_info_exclude_entry(git_common_dir, exclude_pattern):
            return {"status": "skipped_exclude_failed"}
        exclude_added = True

    if changed or not existed:
        try:
            gemini_path.write_text(updated, encoding="utf-8")
        except OSError:
            if exclude_added and git_common_dir is not None and exclude_pattern is not None:
                remove_git_info_exclude_entry(git_common_dir, exclude_pattern)
            return {"status": "skipped_write_failed"}

    # Record in tracked state for clean teardown on `--swarm-rules off` / `uninstall`
    entries = _read_tracked_state(env)
    norm_key = to_posix_path(real_ws).lower() if sys.platform in ("win32", "darwin") else to_posix_path(real_ws)
    existing_entry = next((x for x in entries if x.get("key") == norm_key), None)
    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    if existing_entry is None:
        entries.append(
            {
                "key": norm_key,
                "workspace": str(real_ws),
                "created_file": not existed,
                "git_common_dir": str(git_common_dir) if (exclude_added and git_common_dir) else None,
                "exclude_pattern": exclude_pattern if exclude_added else None,
                "updated_at": now_iso,
            }
        )
    else:
        existing_entry["updated_at"] = now_iso
        if exclude_added and git_common_dir:
            existing_entry["git_common_dir"] = str(git_common_dir)
            existing_entry["exclude_pattern"] = exclude_pattern
    _write_tracked_state(entries, env)

    return {"status": "created" if not existed else ("updated" if changed else "unchanged"), "path": str(gemini_path)}


def cleanup_tracked_swarm_rules(
    *,
    env: dict[str, str] | None = None,
    keep_workspaces: set[str] | None = None,
) -> dict[str, Any]:
    """Remove all managed Swarm CLI blocks from tracked `GEMINI.md` files and `.git/info/exclude`."""
    entries = _read_tracked_state(env)
    if not entries:
        return {"cleaned": 0, "deleted_files": 0, "remaining": 0}
    cleaned = 0
    deleted_files = 0
    kept: list[dict[str, Any]] = []
    for item in entries:
        if keep_workspaces and item.get("key") in keep_workspaces:
            kept.append(item)
            continue
        ws_dir = Path(str(item.get("workspace") or ""))
        gemini_path = ws_dir / "GEMINI.md"
        if gemini_path.is_file() and not gemini_path.is_symlink():
            try:
                raw = gemini_path.read_text(encoding="utf-8", errors="replace")
                new_text, removed, is_empty = strip_marked_block(raw)
                if removed:
                    if is_empty and item.get("created_file"):
                        gemini_path.unlink(missing_ok=True)
                        deleted_files += 1
                    else:
                        gemini_path.write_text(new_text, encoding="utf-8")
                    cleaned += 1
            except OSError:
                pass
        gcd = item.get("git_common_dir")
        ep = item.get("exclude_pattern")
        if gcd and ep:
            remove_git_info_exclude_entry(Path(str(gcd)), str(ep))
    _write_tracked_state(kept, env)
    return {"cleaned": cleaned, "deleted_files": deleted_files, "remaining": len(kept)}
