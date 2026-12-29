"""Bind an installed billion-context plugin directory to the active Python 3 interpreter.

Safe to run on macOS, Linux, and Windows (`python3 scripts/setup_python.py` or `python scripts/setup_python.py`).
Updates `mcp_config.json`, `hooks.json`, and `.python_exe` in place without touching user data or local rules.
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def _is_working_python3(exe: str) -> bool:
    if not exe:
        return False
    try:
        proc = subprocess.run(
            [exe, "-c", "import sys; print(sys.version_info[0])"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        return proc.returncode == 0 and proc.stdout.strip() == "3"
    except Exception:
        return False


def _format_hook_python(py_exe: str, platform: str) -> str:
    """Format the Python executable prefix for `hooks.json` command lines."""
    if platform == "win32":
        # Prefer bare `python` on Windows when PATH resolves to a real Python 3 (avoids cmd/PowerShell space quoting issues).
        which_py = shutil.which("python")
        if which_py and "windowsapps" not in which_py.lower() and _is_working_python3(which_py):
            return "python"
        return f'"{py_exe}"' if " " in py_exe else py_exe
    return shlex.quote(py_exe)


def configure_plugin_python(
    plugin_dir: Path,
    python_exe: str | None = None,
    platform: str | None = None,
) -> dict[str, Any]:
    """Patch `mcp_config.json`, `hooks.json`, and `.python_exe` inside `plugin_dir`."""
    eff_platform = platform or sys.platform
    py_exe = (python_exe or sys.executable or ("python" if eff_platform == "win32" else "python3")).strip()
    hook_py = _format_hook_python(py_exe, eff_platform)
    updated: list[str] = []

    mcp_path = plugin_dir / "mcp_config.json"
    if mcp_path.is_file():
        cfg = json.loads(mcp_path.read_text(encoding="utf-8"))
        servers = cfg.get("mcpServers")
        if isinstance(servers, dict):
            for srv in servers.values():
                if isinstance(srv, dict) and isinstance(srv.get("command"), str):
                    srv["command"] = py_exe
        mcp_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        updated.append("mcp_config.json")

    hooks_path = plugin_dir / "hooks.json"
    if hooks_path.is_file():
        hcfg = json.loads(hooks_path.read_text(encoding="utf-8"))
        hook_cmd = f"{hook_py} scripts/hook_runner.py"

        def _patch_hooks(node: Any) -> None:
            if isinstance(node, dict):
                cmd = node.get("command")
                if isinstance(cmd, str) and "scripts/hook_runner.py" in cmd:
                    node["command"] = hook_cmd
                for v in node.values():
                    _patch_hooks(v)
            elif isinstance(node, list):
                for item in node:
                    _patch_hooks(item)

        _patch_hooks(hcfg)
        hooks_path.write_text(json.dumps(hcfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        updated.append("hooks.json")

    hint_path = plugin_dir / ".python_exe"
    hint_path.write_text(py_exe + "\n", encoding="utf-8")
    updated.append(".python_exe")

    return {"python_exe": py_exe, "hook_python": hook_py, "updated": updated}


def main() -> None:
    plugin_dir = Path(__file__).resolve().parent.parent
    info = configure_plugin_python(plugin_dir)
    print(f"Configured {plugin_dir} to use Python: {info['python_exe']} (hooks: {info['hook_python']})")


if __name__ == "__main__":
    main()
