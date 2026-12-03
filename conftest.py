"""Pytest bootstrap: sanitize foreign PYTHONPATH/site-packages before test collection."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _sanitize_test_environment() -> None:
    own_prefix = str(Path(sys.prefix).resolve())
    foreign_entries: set[str] = set()
    kept: list[str] = []

    for entry in sys.path:
        if not entry:
            kept.append(entry)
            continue
        resolved = str(Path(entry).resolve()) if Path(entry).exists() else entry
        if ("site-packages" in resolved or "dist-packages" in resolved) and not resolved.startswith(own_prefix):
            foreign_entries.add(resolved)
            continue
        kept.append(entry)

    if foreign_entries:
        sys.path[:] = kept
        # Drop any partially/wrongly imported binary modules from foreign site-packages
        for mod_name in list(sys.modules):
            if mod_name.startswith(("lxml", "trafilatura", "tiktoken", "httpx")):
                mod = sys.modules.get(mod_name)
                mod_file = getattr(mod, "__file__", "") or ""
                if mod_file and not str(Path(mod_file).resolve()).startswith(own_prefix):
                    sys.modules.pop(mod_name, None)

    os.environ.pop("PYTHONPATH", None)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))


_sanitize_test_environment()
