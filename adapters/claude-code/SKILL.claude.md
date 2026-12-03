---
name: ai-research-optimizer
description: >-
  Low-cost, high-accuracy web research engine for AI agents. Use this skill whenever
  researching live websites, product specifications, automotive/technical specs, pricing,
  documentation, news, corporate pages, or PDFs — especially when minimizing token usage,
  bytes downloaded, and latency while preserving complete, source-verified facts.
  Automatically negotiates native text/markdown, discovers llms.txt/JSON-LD/REST APIs/RSS,
  uses HTTP 304 ETag caching with section diffs, prunes irrelevant HTML boilerplate, checks
  facet completeness with targeted follow-up fetches, and reports cost telemetry.
license: MIT
compatibility: Python 3.11+ with uv (or venv); requires outbound HTTP/HTTPS network access.
allowed-tools: Bash(python3 scripts/aro_run.py *) Bash(uv run aro *) Read
user-invocable: true
metadata:
  author: ai-research-optimizer
  version: "0.1.0"
  adapter: "claude-code"
---

# AI Research Optimizer (Claude Code Adapter)

This adapter extends the open-standard `SKILL.md` with Claude Code frontmatter (`allowed-tools`, `user-invocable`) so `python3 scripts/aro_run.py` can execute cleanly with minimal permission friction while keeping the core instructions identical.

## Core Execution Workflow

### 1. Run Optimized Research (Default Single-Command Path)

```bash
python3 scripts/aro_run.py research "<URL>" \
  --query "<exact research questions>" \
  --facets "<facet1,facet2,facet3>" \
  --max-tokens 2800
```

### 2. Site Discovery (Before Multi-Page Crawls)

```bash
python3 scripts/aro_run.py discover "<URL>"
```

### 3. Revalidation & Cache Control

```bash
python3 scripts/aro_run.py research "<URL>" --query "<question>" --revalidate
python3 scripts/aro_run.py cache stats
```

### 4. Structured JSON Telemetry

Pass `--format json` to inspect wire bytes, decoded bytes, HTTP request counts, `304` hits, tokenizer estimates, completeness coverage, and verbatim source evidence.

## Fallback & Honesty Rules

- Never bypass CAPTCHAs, login walls, or anti-bot challenges; if blocked (`403`/`429`), report the block and use an authorized alternative source.
- Never hide conflicting values (e.g., trim/regional pricing) or uncertainties.
- If completeness is below 100%, supply an explicit `--extra-url` or state clearly what was absent from the source.

## References

- [Architecture](./references/architecture.md)
- [Discovery Heuristics](./references/discovery-heuristics.md)
- [Platform Integration](./references/platform-integration.md)
