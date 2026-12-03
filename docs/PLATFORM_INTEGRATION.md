# Platform Integration Guide

AI Research Optimizer uses a **single open-standard `SKILL.md` core**, shared Python engine (`aro/`), portable runner (`scripts/aro_run.py`), and lightweight platform-specific adapters.

## 1. Google Antigravity (`agy`)

- **Discovery paths**: Workspace `.agents/skills/ai-research-optimizer/SKILL.md` (hierarchical walk-up to git root), global `~/.agents/skills/ai-research-optimizer/SKILL.md` or `~/.gemini/config/skills/`, or explicit `skills.json` registration via `adapters/antigravity/skills.json`.
- **Progressive Disclosure**: Antigravity loads only `name` and `description` at startup; the full `SKILL.md` body loads only when triggered, and `references/*.md` load only on demand.
- **Execution**: Uses `run_command` to invoke `python3 scripts/aro_run.py research ...`.

## 2. OpenAI Codex (`codex`)

- **Discovery paths**: `~/.codex/skills/ai-research-optimizer/` or workspace `.codex/skills/ai-research-optimizer/`.
- **Adapter**: `agents/openai.yaml` (mirrored in `adapters/codex/agents/openai.yaml`) provides `interface.display_name`, `short_description`, and `default_prompt` (`Use $ai-research-optimizer ...`) matching Codex CLI's native system skill schema.
- **Invocation**: Mention `$ai-research-optimizer` or ask Codex to research a URL; Codex invokes `python3 scripts/aro_run.py ...` inside its shell tool.

## 3. Anthropic Claude Code (`claude`)

- **Discovery paths**: `~/.claude/skills/ai-research-optimizer/` or workspace `.claude/skills/ai-research-optimizer/`.
- **Adapter**: `adapters/claude-code/SKILL.claude.md` extends the standard YAML frontmatter with Claude Code runtime controls:
  - `allowed-tools: Bash(python3 scripts/aro_run.py *) Bash(uv run aro *) Read`
  - `user-invocable: true` (enables manual `/ai-research-optimizer` invocation as well as automatic triggering).
- **Installation**: `scripts/install.py --platforms claude-code` automatically deploys the Claude Code frontmatter variant as `SKILL.md` while sharing `scripts/`, `references/`, and `aro/`.

## 4. OpenCode (`opencode`)

- **Discovery paths**: `~/.config/opencode/skills/ai-research-optimizer/` or workspace `.opencode/skills/ai-research-optimizer/`.
- **Format**: Uses the standard `SKILL.md` directly.

## 5. Hermes

- **Discovery paths**: `~/.hermes/skills/ai-research-optimizer/` (or cloned under `~/.hermes/plugins/ai-research-optimizer/` and symlinked into `~/.hermes/skills/ai-research-optimizer`).
- **Environment isolation**: `scripts/aro_run.py` automatically strips foreign `PYTHONPATH`/`PYTHONHOME` entries so Hermes gateway/terminal sessions with another Python version never shadow `lxml` or other compiled dependencies.

## 6. OpenClaw (`openclaw`)

- **Discovery paths**: `~/.openclaw/skills/ai-research-optimizer/` (also discovers `~/.agents/skills/` and `<workspace>/skills/`).
- **Reload**: Run `openclaw gateway restart` after local installation if the gateway is already running.

## 7. Any Other `SKILL.md` (`agentskills.io`) Runtime

Use `--target` to install directly into any custom skill folder:

```bash
python3 scripts/install.py --target /path/to/your-agent/skills/ai-research-optimizer
```

## Architecture Principle: Minimal Adapter Surface

| Layer | Shared Across All 3 Platforms? | Platform-Specific? |
| :--- | :---: | :---: |
| Core Python engine (`aro/`) | Yes | No |
| Portable CLI runner (`scripts/aro_run.py`) | Yes | No |
| Progressive references (`references/`) | Yes | No |
| Core instructions (`SKILL.md`) | Yes | Minor frontmatter/metadata adapters only |
| Codex UI/prompt metadata (`agents/openai.yaml`) | Ignored safely by others | Codex |
| Claude tool permissions (`allowed-tools`) | Optional in standard | Claude Code |
| Antigravity explicit registry (`skills.json`) | Optional | Antigravity |
