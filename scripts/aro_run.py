#!/usr/bin/env python3
"""Portable skill runner for AI Research Optimizer.

Automatically delegates to the project's .venv (or uv) with a sanitized environment
so polluted PYTHONPATH / PYTHONHOME values from other Python versions or virtualenvs
never break C-extensions (such as lxml) when invoked by AI agents.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _find_venv_python() -> tuple[Path | None, Path]:
    roots = [ROOT]
    root_hint = ROOT / ".aro_source_root"
    if root_hint.exists():
        hint_path = Path(root_hint.read_text(encoding="utf-8").strip())
        if hint_path.exists():
            roots.append(hint_path)
    for base in roots:
        for candidate in (base / ".venv" / "bin" / "python", base / ".venv" / "Scripts" / "python.exe"):
            if candidate.exists():
                return candidate, base
    return None, roots[-1]


def _sanitize_sys_path() -> None:
    """Drop foreign site-packages injected by a polluted PYTHONPATH."""
    own_prefix = str(Path(sys.prefix).resolve())
    cleaned: list[str] = []
    for entry in sys.path:
        if not entry:
            cleaned.append(entry)
            continue
        norm = str(Path(entry).resolve()) if Path(entry).exists() else entry
        is_foreign_site = ("site-packages" in norm or "dist-packages" in norm) and not norm.startswith(own_prefix)
        if not is_foreign_site:
            cleaned.append(entry)
    sys.path[:] = cleaned
    os.environ.pop("PYTHONPATH", None)


def _clean_subprocess_env(project_root: Path) -> dict[str, str]:
    """Build a clean environment free of foreign PYTHONPATH/PYTHONHOME pollution."""
    env = dict(os.environ)
    env.pop("PYTHONHOME", None)
    env["PYTHONPATH"] = str(project_root)
    return env


def main() -> int:
    venv_py, project_root = _find_venv_python()
    current_prefix = Path(sys.prefix).resolve()

    # Prefer the dedicated project .venv directly (compare sys.prefix, not resolved symlinked binary)
    if venv_py:
        venv_prefix = venv_py.parent.parent.resolve()
        has_polluted_env = bool(os.environ.get("PYTHONPATH") or os.environ.get("PYTHONHOME"))
        if current_prefix != venv_prefix or has_polluted_env:
            env = _clean_subprocess_env(project_root)
            return subprocess.call([str(venv_py), "-m", "aro.cli", *sys.argv[1:]], env=env)

    # Already running cleanly inside the right interpreter: still guard sys.path
    _sanitize_sys_path()
    try:
        if str(project_root) not in sys.path:
            sys.path.insert(0, str(project_root))
        from aro.cli import main as cli_main  # noqa: PLC0415

        return cli_main(sys.argv[1:])
    except ImportError:
        pass

    uv_bin = shutil.which("uv")
    if uv_bin:
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        env.pop("PYTHONHOME", None)
        return subprocess.call([uv_bin, "run", "--project", str(project_root), "aro", *sys.argv[1:]], env=env)

    sys.stderr.write(
        "ERROR: AI Research Optimizer dependencies are not installed.\n"
        f"Run `cd {ROOT} && uv sync` (or `pip install -e {ROOT}`) first.\n"
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
