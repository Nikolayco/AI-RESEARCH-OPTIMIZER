#!/usr/bin/env python3
"""Real End-to-End Agent Integration Tests (V0.2).

Runs an actual web research task through:
  1. Google Antigravity (`agy`)
  2. Anthropic Claude Code (`claude`)
  3. OpenAI Codex (`codex`)

Verifies three concrete execution criteria (not merely skill listing):
  - Skill / runner (`aro_run.py` or `aro`) was actually executed
  - Cache/script side-effect or tool-execution trace confirms real execution
  - Factual answers and source URL were accurately transferred into the agent's final output
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "benchmarks" / "results" / "v0.4" / "real_agent_tests.json"
OUT_PATH.parent.mkdir(parents=True, exist_ok=True)

TARGET_URL = "https://blog.cloudflare.com/markdown-for-agents/"
REQUIRED_FACTS = {
    "accept_header": ["accept", "text/markdown"],
    "reduction_80pct": ["80%"],
    "html_tokens_16180": ["16180"],
    "md_tokens_3150": ["3150"],
    "source_url": ["blog.cloudflare.com/markdown-for-agents"],
}


def check_facts(text: str) -> dict[str, Any]:
    norm = re.sub(r"[*_`,]", "", text.lower())
    found = {}
    for fid, pats in REQUIRED_FACTS.items():
        found[fid] = all(p in norm for p in pats)
    passed = sum(1 for v in found.values() if v)
    return {
        "checks": found,
        "facts_passed": passed,
        "facts_total": len(REQUIRED_FACTS),
        "all_facts_passed": passed == len(REQUIRED_FACTS),
    }


def make_prompt(cache_file: Path) -> str:
    return (
        f"Use the ai-research-optimizer skill (run its scripts/aro_run.py helper with "
        f"--cache-path {cache_file}) to research {TARGET_URL}. "
        f"Answer concisely with exact numbers and the exact source URL:\n"
        f"1. What HTTP request header triggers Cloudflare Markdown for Agents?\n"
        f"2. What token reduction percentage and example HTML vs Markdown token counts are reported?"
    )


def run_claude_test() -> dict[str, Any]:
    if not shutil.which("claude"):
        return {"platform": "claude-code", "available": False, "passed": False, "error": "claude CLI not found"}
    with tempfile.TemporaryDirectory(prefix="aro_agent_claude_") as tmp:
        cache_file = Path(tmp) / "claude_cache.sqlite3"
        prompt = make_prompt(cache_file)
        t0 = time.perf_counter()
        proc = subprocess.run(
            [
                "claude",
                "-p",
                "--model",
                "haiku",
                "--output-format",
                "json",
                "--allowedTools",
                "Bash,Read,Skill",
                "--no-session-persistence",
                prompt,
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        cache_created = cache_file.exists() and cache_file.stat().st_size > 0
        answer = ""
        raw_ok = proc.returncode == 0
        if raw_ok:
            try:
                data = json.loads(proc.stdout)
                answer = data.get("result", "")
            except Exception:
                answer = proc.stdout
        else:
            answer = proc.stderr or proc.stdout
        facts = check_facts(answer)
        script_invoked = cache_created or ("aro_run.py" in (proc.stdout + proc.stderr))
        return {
            "platform": "claude-code",
            "available": True,
            "returncode": proc.returncode,
            "elapsed_ms": elapsed_ms,
            "cache_side_effect_verified": cache_created,
            "script_invoked": script_invoked,
            "facts": facts,
            "passed": bool(raw_ok and script_invoked and facts["all_facts_passed"]),
            "answer_preview": answer[:600],
        }


def run_codex_test() -> dict[str, Any]:
    if not shutil.which("codex"):
        return {"platform": "codex", "available": False, "passed": False, "error": "codex CLI not found"}
    with tempfile.TemporaryDirectory(prefix="aro_agent_codex_") as tmp:
        cache_file = Path(tmp) / "codex_cache.sqlite3"
        prompt = make_prompt(cache_file)
        t0 = time.perf_counter()
        proc = subprocess.run(
            [
                "codex",
                "exec",
                "--skip-git-repo-check",
                "--dangerously-bypass-approvals-and-sandbox",
                "--json",
                prompt,
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=150,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        cache_created = cache_file.exists() and cache_file.stat().st_size > 0
        combined = proc.stdout + "\n" + proc.stderr
        # Extract agent_message text from codex JSONL events
        messages: list[str] = []
        commands: list[str] = []
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
                item = ev.get("item", {})
                if item.get("type") == "agent_message" and item.get("text"):
                    messages.append(item["text"])
                if item.get("type") == "command_execution" and item.get("command"):
                    commands.append(item["command"])
            except Exception:
                continue
        answer = "\n".join(messages) if messages else combined[-1000:]
        facts = check_facts(answer)
        script_invoked = cache_created or any("aro_run.py" in c or "aro " in c for c in commands)
        return {
            "platform": "codex",
            "available": True,
            "returncode": proc.returncode,
            "elapsed_ms": elapsed_ms,
            "cache_side_effect_verified": cache_created,
            "commands_observed": commands[:5],
            "script_invoked": script_invoked,
            "facts": facts,
            "passed": bool(proc.returncode == 0 and script_invoked and facts["all_facts_passed"]),
            "answer_preview": answer[:600],
        }


def run_agy_test() -> dict[str, Any]:
    if not shutil.which("agy"):
        return {"platform": "antigravity", "available": False, "passed": False, "error": "agy CLI not found"}
    with tempfile.TemporaryDirectory(prefix="aro_agent_agy_") as tmp:
        cache_file = Path(tmp) / "agy_cache.sqlite3"
        prompt = make_prompt(cache_file)
        t0 = time.perf_counter()
        proc = subprocess.run(
            ["agy", "-p", prompt],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=150,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        cache_created = cache_file.exists() and cache_file.stat().st_size > 0
        answer = proc.stdout.strip() or proc.stderr.strip()
        facts = check_facts(answer)
        script_invoked = cache_created or ("aro_run.py" in (proc.stdout + proc.stderr))
        return {
            "platform": "antigravity",
            "available": True,
            "returncode": proc.returncode,
            "elapsed_ms": elapsed_ms,
            "cache_side_effect_verified": cache_created,
            "script_invoked": script_invoked,
            "facts": facts,
            "passed": bool(proc.returncode == 0 and script_invoked and facts["all_facts_passed"]),
            "answer_preview": answer[:600],
        }


def run_opencode_test() -> dict[str, Any]:
    if not shutil.which("opencode"):
        return {"platform": "opencode", "available": False, "passed": False, "error": "opencode CLI not found"}
    with tempfile.TemporaryDirectory(prefix="aro_agent_opencode_") as tmp:
        cache_file = Path(tmp) / "opencode_cache.sqlite3"
        prompt = make_prompt(cache_file)
        t0 = time.perf_counter()
        proc = subprocess.run(
            ["opencode", "run", "--archived", "--auto", prompt],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=150,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        cache_created = cache_file.exists() and cache_file.stat().st_size > 0
        answer = proc.stdout.strip() or proc.stderr.strip()
        facts = check_facts(answer)
        script_invoked = cache_created or ("aro_run.py" in (proc.stdout + proc.stderr))
        return {
            "platform": "opencode",
            "available": True,
            "returncode": proc.returncode,
            "elapsed_ms": elapsed_ms,
            "cache_side_effect_verified": cache_created,
            "script_invoked": script_invoked,
            "facts": facts,
            "passed": bool(proc.returncode == 0 and script_invoked and facts["all_facts_passed"]),
            "answer_preview": answer[:600],
        }


def main() -> int:
    print("=== V0.4 Real End-to-End 4-Platform Agent Integration Tests ===", flush=True)
    results = []
    for name, fn in [
        ("claude-code", run_claude_test),
        ("codex", run_codex_test),
        ("antigravity", run_agy_test),
        ("opencode", run_opencode_test),
    ]:
        print(f"Testing {name}...", flush=True)
        try:
            r = fn()
        except subprocess.TimeoutExpired:
            r = {"platform": name, "available": True, "passed": False, "error": "timeout"}
        except Exception as exc:
            r = {"platform": name, "available": True, "passed": False, "error": str(exc)}
        results.append(r)
        print(
            f"  -> {name}: passed={r.get('passed')}, cache_verified={r.get('cache_side_effect_verified')}, "
            f"script_invoked={r.get('script_invoked')}, facts={r.get('facts', {}).get('facts_passed')}/{r.get('facts', {}).get('facts_total')}, "
            f"elapsed={r.get('elapsed_ms')}ms",
            flush=True,
        )

    payload = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target_url": TARGET_URL,
        "results": results,
        "all_passed": all(r.get("passed", False) for r in results),
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
