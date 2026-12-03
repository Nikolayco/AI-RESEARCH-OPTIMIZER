# Tri-Platform Integration Reference

AI Research Optimizer follows the **Agent Skills open standard** (`agentskills.io`) with one shared `SKILL.md`, shared Python engine (`aro/` + `scripts/aro_run.py`), and minimal platform adapters.

## Verified Platform Support Matrix

| Feature | Google Antigravity (`agy`) | OpenAI Codex (`codex`) | Anthropic Claude Code (`claude`) |
| :--- | :--- | :--- | :--- |
| Workspace skill path | `.agents/skills/ai-research-optimizer/` | `.codex/skills/ai-research-optimizer/` | `.claude/skills/ai-research-optimizer/` |
| Global user skill path | `~/.agents/skills/ai-research-optimizer/` | `~/.codex/skills/ai-research-optimizer/` | `~/.claude/skills/ai-research-optimizer/` |
| Core manifest | `SKILL.md` (`name`, `description`) | `SKILL.md` + `agents/openai.yaml` | `SKILL.md` + `allowed-tools`, `user-invocable` |
| Registration / Adapter | `adapters/antigravity/skills.json` | `adapters/codex/agents/openai.yaml` | `adapters/claude-code/SKILL.claude.md` |
| Script invocation | `python3 scripts/aro_run.py ...` | `python3 scripts/aro_run.py ...` | `python3 scripts/aro_run.py ...` |

## Installation

```bash
# Global installation for all 3 platforms
python3 scripts/install.py --platforms all

# Or workspace-local installation
python3 scripts/install.py --platforms all --workspace /path/to/your/project

# Verify discovery & execution across all 3 platforms
python3 scripts/verify_platforms.py
```
