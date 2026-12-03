#!/usr/bin/env python3
"""Verify AI Research Optimizer compatibility across Google Antigravity, OpenAI Codex, and Anthropic Claude Code."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def parse_frontmatter(path: Path) -> tuple[dict, str]:
    raw = path.read_text(encoding="utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", raw, re.DOTALL)
    if not m:
        raise ValueError(f"Missing YAML frontmatter in {path}")
    return yaml.safe_load(m.group(1)), m.group(2)


def validate_open_standard() -> dict:
    fm, body = parse_frontmatter(ROOT / "SKILL.md")
    name = fm.get("name", "")
    desc = fm.get("description", "")
    assert re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}[a-z0-9]", name), f"Invalid skill name: {name}"
    assert 20 <= len(desc) <= 1024, f"Description length out of spec: {len(desc)}"
    assert len(body.splitlines()) < 500, "SKILL.md exceeds 500-line progressive disclosure guideline"
    for ref in ("references/architecture.md", "references/discovery-heuristics.md", "references/platform-integration.md", "scripts/aro_run.py"):
        assert (ROOT / ref).exists(), f"Missing bundled resource: {ref}"
    return {"passed": True, "name": name, "description_chars": len(desc), "body_lines": len(body.splitlines())}


def validate_adapters() -> dict:
    # 1. Antigravity skills.json
    agy_cfg = json.loads((ROOT / "adapters" / "antigravity" / "skills.json").read_text(encoding="utf-8"))
    assert "skills" in agy_cfg and agy_cfg["skills"][0]["name"] == "ai-research-optimizer"

    # 2. Codex agents/openai.yaml
    codex_cfg = yaml.safe_load((ROOT / "agents" / "openai.yaml").read_text(encoding="utf-8"))
    assert "interface" in codex_cfg
    for k in ("display_name", "short_description", "default_prompt"):
        assert codex_cfg["interface"].get(k), f"Missing Codex interface.{k}"

    # 3. Claude Code SKILL.claude.md
    cl_fm, _ = parse_frontmatter(ROOT / "adapters" / "claude-code" / "SKILL.claude.md")
    assert cl_fm.get("name") == "ai-research-optimizer"
    assert cl_fm.get("allowed-tools"), "Missing Claude allowed-tools"
    assert cl_fm.get("user-invocable") is True

    return {"antigravity": True, "codex": True, "claude_code": True}


def test_staged_workspace_install() -> dict:
    with tempfile.TemporaryDirectory(prefix="aro_platform_verify_") as tmp:
        ws = Path(tmp)
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "install.py"), "--platforms", "all", "--workspace", str(ws)],
            capture_output=True,
            text=True,
            check=True,
        )
        results = {}
        for name, rel in (
            ("antigravity", ".agents/skills/ai-research-optimizer"),
            ("claude-code", ".claude/skills/ai-research-optimizer"),
            ("codex", ".codex/skills/ai-research-optimizer"),
            ("opencode", ".opencode/skills/ai-research-optimizer"),
            ("hermes", ".hermes/skills/ai-research-optimizer"),
            ("openclaw", "skills/ai-research-optimizer"),
        ):
            skill_dir = ws / rel
            assert (skill_dir / "SKILL.md").exists(), f"Missing SKILL.md for {name}"
            runner = skill_dir / "scripts" / "aro_run.py"
            assert runner.exists(), f"Missing aro_run.py for {name}"
            # Verify runner executes cleanly from staged path!
            run_p = subprocess.run(
                [sys.executable, str(runner), "cache", "stats"],
                capture_output=True,
                text=True,
                check=True,
            )
            stats = json.loads(run_p.stdout)
            results[name] = {
                "installed_path": str(skill_dir),
                "runner_exit_code": run_p.returncode,
                "cache_stats_ok": "entries" in stats,
            }
        return {"install_stdout": proc.stdout.strip().splitlines(), "platforms": results}


def check_live_clis() -> dict:
    cli_info = {}
    for label, cmd in (
        ("antigravity", ["agy", "--version"]),
        ("claude-code", ["claude", "--version"]),
        ("codex", ["codex", "--version"]),
    ):
        bin_path = shutil.which(cmd[0])
        if not bin_path:
            cli_info[label] = {"installed": False}
            continue
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        cli_info[label] = {
            "installed": True,
            "binary": bin_path,
            "version": (p.stdout or p.stderr).strip().splitlines()[0] if (p.stdout or p.stderr) else "",
        }
    return cli_info


def main() -> int:
    report = {
        "open_standard": validate_open_standard(),
        "adapters": validate_adapters(),
        "staged_install_and_runner": test_staged_workspace_install(),
        "installed_clis": check_live_clis(),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
