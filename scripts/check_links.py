#!/usr/bin/env python3
"""Verify all local Markdown links across repository documentation (ignoring fenced/inline code)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".venv", ".pytest_cache", "dist", "build", "__pycache__"}


def strip_code(md: str) -> str:
    md = re.sub(r"```[\s\S]*?```", "", md)
    md = re.sub(r"`[^`\n]+`", "", md)
    return md


def main() -> int:
    broken: list[tuple[str, str]] = []
    checked = 0
    for path in sorted(ROOT.rglob("*.md")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        text = strip_code(path.read_text(encoding="utf-8"))
        for target in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", text):
            target = target.strip()
            if not target or target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            checked += 1
            rel_file = target.split("#", 1)[0]
            resolved = (path.parent / rel_file).resolve()
            # Adapter templates (e.g. adapters/claude-code/SKILL.claude.md) are installed at skill root
            if not resolved.exists() and "adapters" in path.parts:
                resolved = (ROOT / rel_file).resolve()
            if not resolved.exists():
                broken.append((str(path.relative_to(ROOT)), target))

    if broken:
        print(f"FAIL: {len(broken)} broken local Markdown link(s) out of {checked} checked:")
        for src, tgt in broken:
            print(f"  - {src} -> {tgt}")
        return 1
    print(f"OK: {checked} local Markdown links verified across repository.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
