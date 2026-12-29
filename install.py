"""Install or uninstall the billion-context plugin into Antigravity's global plugins directory."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

SOURCE_DIR = Path(__file__).resolve().parent / "plugin"
TARGET_DIR = Path.home() / ".gemini" / "config" / "plugins" / "billion-context"

IGNORE_NAMES = {"__pycache__", ".pytest_cache", "data"}


def _should_ignore(rel_parts: tuple[str, ...]) -> bool:
    return any(part in IGNORE_NAMES or part.endswith(".pyc") for part in rel_parts)


def install(python_exe: str | None = None) -> None:
    if not SOURCE_DIR.exists():
        raise FileNotFoundError(f"Plugin source directory not found: {SOURCE_DIR}")

    TARGET_DIR.mkdir(parents=True, exist_ok=True)
    copied = 0
    expected_files: set[Path] = {Path(".python_exe")}
    for src in SOURCE_DIR.rglob("*"):
        rel = src.relative_to(SOURCE_DIR)
        if _should_ignore(rel.parts):
            continue
        dst = TARGET_DIR / rel
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
        else:
            expected_files.add(rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1

    # Bind installed mcp_config.json, hooks.json & .python_exe to the verified Python 3 interpreter
    # (fixes macOS/Linux missing `python` binary AND Windows Microsoft Store `python3` stub!).
    scripts_dir = str(SOURCE_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    if str(SOURCE_DIR) not in sys.path:
        sys.path.insert(0, str(SOURCE_DIR))
    from setup_python import configure_plugin_python  # noqa: E402
    from core.agy_compat import read_agy_config, render_compact_plugin_rules  # noqa: E402

    py_info = configure_plugin_python(TARGET_DIR, python_exe=python_exe or sys.executable)

    # Preserve default rules backup and honor persisted `--rules-profile compact` (agy-fast #194)
    rules_dst = TARGET_DIR / "rules" / "AGENTS.md"
    rules_backup = TARGET_DIR / "scripts" / ".rules-default.md"
    if rules_dst.is_file():
        rules_backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rules_dst, rules_backup)
        expected_files.add(Path("scripts") / ".rules-default.md")
        cfg = read_agy_config()
        if str(cfg.get("rulesProfile") or "").strip().lower() == "compact":
            rules_dst.write_text(render_compact_plugin_rules(), encoding="utf-8")

    # Prune obsolete files left behind from older versions (never touching data/ or user rules/*.local.md)
    removed = 0
    for existing in sorted(TARGET_DIR.rglob("*"), reverse=True):
        rel = existing.relative_to(TARGET_DIR)
        if _should_ignore(rel.parts):
            continue
        if len(rel.parts) == 2 and rel.parts[0] == "rules" and rel.parts[1].lower().endswith(".local.md"):
            continue
        if existing.is_file() and rel not in expected_files:
            try:
                existing.unlink()
                removed += 1
            except OSError:
                pass
        elif existing.is_dir() and not any(existing.iterdir()):
            try:
                existing.rmdir()
            except OSError:
                pass

    suffix = f" (pruned {removed} stale file(s))" if removed else ""
    print(
        f"Synced {copied} files for billion-context plugin to: {TARGET_DIR}{suffix} "
        f"[python={py_info['python_exe']}]"
    )


def uninstall() -> None:
    # Cleanly remove managed Swarm Worker CLI blocks & .git/info/exclude entries (agy-fast #247)
    try:
        if str(SOURCE_DIR) not in sys.path:
            sys.path.insert(0, str(SOURCE_DIR))
        from core.agy_swarm_rules import cleanup_tracked_swarm_rules

        cleaned = cleanup_tracked_swarm_rules()
        if cleaned.get("cleaned") or cleaned.get("deleted_files"):
            print(
                f"Cleaned Swarm CLI GEMINI.md rules in {cleaned['cleaned']} workspace(s) "
                f"(deleted {cleaned['deleted_files']} managed file(s))."
            )
    except Exception:
        pass
    if TARGET_DIR.exists():
        shutil.rmtree(TARGET_DIR)
        print(f"Removed plugin directory: {TARGET_DIR}")
    else:
        print(f"Plugin directory not present: {TARGET_DIR}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage billion-context Antigravity plugin installation")
    parser.add_argument("--uninstall", action="store_true", help="Remove the plugin from ~/.gemini/config/plugins/")
    args = parser.parse_args()
    if args.uninstall:
        uninstall()
    else:
        install()


if __name__ == "__main__":
    main()
