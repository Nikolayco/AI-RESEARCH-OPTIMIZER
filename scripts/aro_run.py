#!/usr/bin/env python3
"""Portable skill runner for AI Research Optimizer.

Automatically delegates to the project's uv environment or local .venv so agents
across Antigravity, Codex, and Claude Code can run `python3 scripts/aro_run.py ...`
without manual virtualenv activation.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _find_venv_python() -> Path | None:
    roots = [ROOT]
    root_hint = ROOT / ".aro_source_root"
    if root_hint.exists():
        hint_path = Path(root_hint.read_text(encoding="utf-8").strip())
        if hint_path.exists():
            roots.append(hint_path)
    for base in roots:
        for candidate in (base / ".venv" / "bin" / "python", base / ".venv" / "Scripts" / "python.exe"):
            if candidate.exists():
                return candidate
    return None


def main() -> int:
    # If already running inside the project venv (or aro + deps are importable), run directly
    try:
        sys.path.insert(0, str(ROOT))
        from aro.cli import main as cli_main  # noqa: PLC0415

        return cli_main(sys.argv[1:])
    except ImportError:
        pass

    venv_py = _find_venv_python()
    if venv_py and Path(sys.executable).resolve() != venv_py.resolve():
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        return subprocess.call([str(venv_py), "-m", "aro.cli", *sys.argv[1:]], env=env)

    uv_bin = shutil.which("uv")
    if uv_bin:
        return subprocess.call([uv_bin, "run", "--project", str(ROOT), "aro", *sys.argv[1:]])

    sys.stderr.write(
        "ERROR: AI Research Optimizer dependencies are not installed.\n"
        f"Run `cd {ROOT} && uv sync` (or `pip install -e {ROOT}`) first.\n"
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
