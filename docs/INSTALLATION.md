# Installation Guide

## Prerequisites

- Python **3.11+** (tested on Python 3.13.5)
- [`uv`](https://docs.astral.sh/uv/) (recommended) or standard `venv` + `pip`
- Outbound HTTPS network access for live web research

## 1. Setup the Engine

```bash
git clone https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER.git
cd AI-RESEARCH-OPTIMIZER
uv sync
```

Verify the CLI works:

```bash
uv run aro --help
python3 scripts/aro_run.py cache stats
```

## 2. Install as an Agent Skill

Install across **Google Antigravity**, **Anthropic Claude Code**, **OpenAI Codex**, **OpenCode**, **Hermes**, and **OpenClaw** in one command:

```bash
# Install globally for all supported platforms
python3 scripts/install.py --platforms all

# Or install only for specific platform(s)
python3 scripts/install.py --platforms antigravity claude-code codex opencode hermes openclaw

# Or install into any custom SKILL.md-compatible directory
python3 scripts/install.py --target /path/to/agent/skills/ai-research-optimizer

# Or install into a specific project workspace
python3 scripts/install.py --platforms all --workspace /path/to/project
```

## 3. Verify All Platforms

```bash
python3 scripts/verify_platforms.py
```

## 4. Run Automated Tests

```bash
uv run pytest -v
```
