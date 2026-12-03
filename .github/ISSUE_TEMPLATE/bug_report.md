---
name: Bug Report
about: Report a reproducible bug in discovery, fetching, extraction, caching, optimization, or platform installation.
title: "[Bug]: "
labels: bug
---

## Summary
A clear, concise description of the bug.

## Environment
- OS: (e.g., Ubuntu 24.04, macOS 15)
- Python version: (e.g., `python3 --version`)
- Package version / commit: (e.g., `0.1.0` / `git rev-parse --short HEAD`)
- Agent platform (if applicable): (e.g., Antigravity, Claude Code, Codex, OpenCode, Hermes, OpenClaw, CLI-only)

## Steps to Reproduce
```bash
# Exact command run (redact any private URLs or headers)
uv run aro research "<URL>" --query "<QUERY>"
```

## Expected Behavior
What should have happened.

## Actual Behavior
What actually happened (include relevant stdout/stderr, `--format json` telemetry, or warnings).

## Additional Context
If related to a specific public website format (HTML table, JSON-LD, PDF, `text/markdown`, sitemap), mention the content type and HTTP status code.
