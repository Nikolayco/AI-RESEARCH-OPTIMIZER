#!/usr/bin/env python3
"""Cross-platform installer for AI Research Optimizer Agent Skill.

Supports:
- Google Antigravity (~/.agents/skills/ai-research-optimizer)
- Anthropic Claude Code (~/.claude/skills/ai-research-optimizer)
- OpenAI Codex (~/.codex/skills/ai-research-optimizer)
- OpenCode (~/.config/opencode/skills/ai-research-optimizer)
- Hermes (~/.hermes/skills/ai-research-optimizer)
- OpenClaw (~/.openclaw/skills/ai-research-optimizer)
- Any custom SKILL.md-compatible agent via --target <dir>
"""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_NAME = "ai-research-optimizer"

PLATFORM_TARGETS = {
    "antigravity": Path.home() / ".agents" / "skills" / SKILL_NAME,
    "claude-code": Path.home() / ".claude" / "skills" / SKILL_NAME,
    "codex": Path.home() / ".codex" / "skills" / SKILL_NAME,
    "opencode": Path.home() / ".config" / "opencode" / "skills" / SKILL_NAME,
    "hermes": Path.home() / ".hermes" / "skills" / SKILL_NAME,
    "openclaw": Path.home() / ".openclaw" / "skills" / SKILL_NAME,
}


def install_platform(platform: str, target_dir: Path, mode: str = "symlink", dry_run: bool = False) -> dict:
    if dry_run:
        return {"platform": platform, "target": str(target_dir), "mode": mode, "status": "dry_run"}

    target_dir.parent.mkdir(parents=True, exist_ok=True)
    if target_dir.is_symlink() or target_dir.exists():
        if target_dir.is_symlink():
            target_dir.unlink()
        else:
            shutil.rmtree(target_dir)

    if mode == "symlink" and platform != "claude-code":
        os.symlink(ROOT, target_dir)
    else:
        target_dir.mkdir(parents=True, exist_ok=True)
        # Copy or symlink core assets; for Claude Code apply Claude-specific frontmatter adapter
        if platform == "claude-code":
            claude_skill = ROOT / "adapters" / "claude-code" / "SKILL.claude.md"
            shutil.copy2(claude_skill, target_dir / "SKILL.md")
        else:
            shutil.copy2(ROOT / "SKILL.md", target_dir / "SKILL.md")

        for sub in ("scripts", "references", "agents", "aro"):
            src = ROOT / sub
            if src.exists():
                if mode == "symlink":
                    os.symlink(src, target_dir / sub)
                else:
                    shutil.copytree(src, target_dir / sub)
        # Record source repo root so copied skill installs reuse the existing .venv automatically
        (target_dir / ".aro_source_root").write_text(str(ROOT), encoding="utf-8")
        if (ROOT / ".venv").exists() and mode == "symlink":
            os.symlink(ROOT / ".venv", target_dir / ".venv")

    return {"platform": platform, "target": str(target_dir), "mode": mode, "status": "installed"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Install AI Research Optimizer skill across AI agent platforms")
    parser.add_argument(
        "--platforms",
        nargs="+",
        choices=["antigravity", "claude-code", "codex", "opencode", "hermes", "openclaw", "all"],
        default=["all"],
    )
    parser.add_argument("--mode", choices=["copy", "symlink"], default="copy")
    parser.add_argument("--workspace", type=Path, default=None, help="Install into a specific workspace instead of $HOME")
    parser.add_argument("--target", type=Path, default=None, help="Install directly into any custom SKILL.md directory")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.target:
        res = install_platform("custom", args.target, mode=args.mode, dry_run=args.dry_run)
        print(f"[{res['status'].upper()}] {res['platform']} -> {res['target']} ({res['mode']})")
        return 0

    selected = (
        ["antigravity", "claude-code", "codex", "opencode", "hermes", "openclaw"]
        if "all" in args.platforms
        else args.platforms
    )
    for p in selected:
        if args.workspace:
            base_map = {
                "antigravity": args.workspace / ".agents" / "skills" / SKILL_NAME,
                "claude-code": args.workspace / ".claude" / "skills" / SKILL_NAME,
                "codex": args.workspace / ".codex" / "skills" / SKILL_NAME,
                "opencode": args.workspace / ".opencode" / "skills" / SKILL_NAME,
                "hermes": args.workspace / ".hermes" / "skills" / SKILL_NAME,
                "openclaw": args.workspace / "skills" / SKILL_NAME,
            }
            target = base_map[p]
        else:
            target = PLATFORM_TARGETS[p]
        res = install_platform(p, target, mode=args.mode, dry_run=args.dry_run)
        print(f"[{res['status'].upper()}] {res['platform']} -> {res['target']} ({res['mode']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
