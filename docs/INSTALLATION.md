# Installation Guide

## Prerequisites

- **Python 3.11+** (tested on Python 3.13.5)
- **[`uv`](https://docs.astral.sh/uv/)** (recommended) or a standard Python `venv` + `pip`
- Outbound HTTP/HTTPS network access for live web research

---

## 1. Install the Engine

### Using `uv` (Recommended)

```bash
git clone https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER.git
cd AI-RESEARCH-OPTIMIZER
uv sync
```

Verify the CLI and portable runner:

```bash
uv run aro --help
python3 scripts/aro_run.py cache stats
```

### Using Standard `venv` + `pip`

```bash
git clone https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER.git
cd AI-RESEARCH-OPTIMIZER
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/aro --help
```

---

## 2. Install as an Agent Skill

AI Research Optimizer follows the open `SKILL.md` (`agentskills.io`) format and includes a cross-platform installer (`scripts/install.py`).

```bash
# Install globally for all supported platforms
python3 scripts/install.py --platforms all

# Or install only for selected platform(s)
python3 scripts/install.py --platforms antigravity claude-code codex opencode hermes openclaw

# Or install into any custom SKILL.md directory
python3 scripts/install.py --target /path/to/your-agent/skills/ai-research-optimizer

# Or install into a specific project workspace instead of $HOME
python3 scripts/install.py --platforms all --workspace /path/to/your/project
```

### Default Global Install Locations

| Platform Flag | Default Global Path |
| :--- | :--- |
| `antigravity` | `~/.agents/skills/ai-research-optimizer/` |
| `claude-code` | `~/.claude/skills/ai-research-optimizer/` |
| `codex` | `~/.codex/skills/ai-research-optimizer/` |
| `opencode` | `~/.config/opencode/skills/ai-research-optimizer/` |
| `hermes` | `~/.hermes/skills/ai-research-optimizer/` |
| `openclaw` | `~/.openclaw/skills/ai-research-optimizer/` |

> **Why `--mode copy` is the default:** Some agent runtimes (verified on Google Antigravity `agy 1.5.23`) do not scan workspace skill symlinks pointing outside the repository root. Copy mode writes a `.aro_source_root` pointer so `scripts/aro_run.py` reuses your existing `.venv` automatically without duplicating dependencies.

---

## 3. Verify Your Installation

```bash
# Run unit & integration tests (9 tests, including polluted PYTHONPATH isolation)
uv run pytest -v

# Validate SKILL.md spec compliance, adapters, and staged installs across all 6 platforms
python3 scripts/verify_platforms.py
```

For platform-specific notes (OpenClaw gateway reload, Hermes plugin symlinking, Claude Code `allowed-tools`), see [docs/PLATFORM_INTEGRATION.md](./PLATFORM_INTEGRATION.md).
