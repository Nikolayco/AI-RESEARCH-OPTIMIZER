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
metadata:
  author: ai-research-optimizer
  version: "0.1.0"
  platforms: "google-antigravity,openai-codex,anthropic-claude-code,opencode,hermes,openclaw"
---

# AI Research Optimizer

Achieve **maximum factual accuracy with minimum transferred bytes and prompt tokens** — without dropping critical details.

## Why Use This Workflow Instead of Raw Web Fetch

Raw web pages routinely contain 80–95% HTML markup, navigation, scripts, cookie banners, and unrelated sections. Fetching them naively inflates prompt tokens, slows inference, and causes agents to miss specs buried in tables or JSON-LD. This skill runs a local, zero-API-key optimization pipeline before text ever enters the model context.

## Core Execution Workflow

### 1. Run Optimized Research (Default Single-Command Path)

Execute the bundled runner script with the target URL, your research question(s), and comma-separated required facets (so the Completeness Check verifies nothing is missed):

```bash
python3 scripts/aro_run.py research "<URL>" \
  --query "<exact research questions>" \
  --facets "<facet1,facet2,facet3>" \
  --max-tokens 2800
```

What this performs automatically:
1. **Smart Discovery & Content Negotiation**: Sends `Accept: text/markdown, application/json, text/html` and checks known lightweight REST endpoints (e.g., Shopify `.json`, arXiv API) before downloading heavy HTML.
2. **Smart Cache (HTTP 304 + Delta Diff)**: Reuses fresh local cache or sends `If-None-Match` / `If-Modified-Since` for `304 Not Modified` (0 body bytes). If content changed, highlights changed sections (`UPDATED`). Never persists `Cache-Control: private|no-store`, auth/cookie requests, or sensitive URLs.
3. **Intelligent Extraction**: Preserves Markdown tables, JSON-LD/Schema.org structured data, `<dl>` spec lists, prices, links, image alt metadata, video caption tracks, and selective PDF pages while stripping boilerplate.
4. **Context Optimization**: Deduplicates repeated text, ranks sections by query & facet relevance, enforces the token budget, and explicitly surfaces **conflicts** (e.g., multiple trim/plan prices) and **uncertainties**.
5. **Source Verification**: Outputs canonical URL, publication/update date, access timestamp, extraction method, and verbatim evidence quotes.
6. **Completeness Check**: Verifies all required facets appear in the extracted context; if any facet is missing, automatically follows up to `--max-followups` targeted same-domain links (from in-page links, `llms.txt`, or `sitemap.xml`).

### 2. Inspect a Site's Structure First (Multi-Page or Unknown Site)

When starting from a homepage or planning multi-page research, run discovery first:

```bash
python3 scripts/aro_run.py discover "<URL>"
```

Inspect `preferred_strategy`, `supports_markdown_negotiation`, `llms_txt_url`, `sitemaps`, `api_endpoints`, and `robots_allowed` before fetching pages.

### 3. Revalidate Changed Pages or Inspect Cache

```bash
# Force conditional HTTP 304 check and diff detection on a previously fetched URL
python3 scripts/aro_run.py research "<URL>" --query "<question>" --revalidate

# Inspect or clear cache
python3 scripts/aro_run.py cache stats
python3 scripts/aro_run.py cache clear
```

### 4. Structured JSON Output (For Pipelines & Telemetry)

Pass `--format json` when you need machine-readable telemetry (`wire_bytes`, `decoded_bytes`, `http_requests`, `http_304_hits`, `payload_tokens_estimated`, `completeness`, `evidence`).

## Fallback & Honesty Rules

- **Blocked / 403 / 429 / Timeout**: The runner automatically tries `Accept: text/markdown` -> standard HTML `Accept` -> lightweight alternates (`llms.txt`, RSS, API). If the target enforces bot protection or CAPTCHA, **never bypass it** — report the block and switch to an authorized public source or ask the user.
- **Incomplete Coverage**: If `Completeness < 100%` after targeted follow-ups, either supply a specific sub-page with `--extra-url` or explicitly report which requested field was not found in the source.
- **Never Hide Conflicts**: Preserve variant/regional differences and caveats verbatim in your final answer.

## Deep References (Load On Demand)

- Pipeline architecture & component specs: [references/architecture.md](./references/architecture.md)
- Discovery & format selection heuristics: [references/discovery-heuristics.md](./references/discovery-heuristics.md)
- Tri-platform setup (Antigravity, Codex, Claude Code): [references/platform-integration.md](./references/platform-integration.md)
