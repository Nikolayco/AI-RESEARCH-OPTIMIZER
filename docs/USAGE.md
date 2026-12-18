# Usage Guide

This guide covers all CLI commands, flags, Python API patterns, and cache workflows supported by **AI Research Optimizer (`aro`)** `v0.3.0`.

---

## 1. CLI Overview

You can invoke the engine either via `uv run aro ...` (inside the repo) or via the portable skill runner `python3 scripts/aro_run.py ...` (from anywhere, with automatic `.venv` discovery and `PYTHONPATH` isolation).

### Global Options (placed before the subcommand)

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--cache-path PATH` | `~/.cache/ai-research-optimizer/cache.sqlite3` | Custom SQLite cache file path |
| `--no-cache` | `false` | Disable reading from and writing to local cache |
| `--timeout SECONDS` | `15.0` | HTTP request timeout in seconds |

---

## 2. `aro research`

Runs the full discovery → fetch → extraction → optimization → verification → completeness pipeline.

```bash
uv run aro research "<URL>" \
  --query "<research question(s)>" \
  [--facets "facet1,facet2,..."] \
  [--max-tokens 2800] \
  [--max-followups 2] \
  [--full-discovery] \
  [--revalidate] \
  [--no-cache] \
  [--browser-fallback] \
  [--extra-url "<URL2>"] \
  [--format markdown|json]
```

### Options Reference

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--query`, `-q` *(required)* | — | Research question(s) used for BM25 ranking and evidence selection |
| `--facets`, `-f` | auto-inferred | Comma-separated required facets checked by Completeness Check (e.g., `engine,transmission,fuel_consumption,trunk_volume`) |
| `--max-tokens` | `2800` | Maximum `tiktoken` (`cl100k_base`) token budget for the optimized context |
| `--max-followups` | `2` | Maximum targeted same-domain follow-up pages fetched if required facets are missing (`0` disables follow-ups) |
| `--full-discovery` | `false` | Run full domain discovery (`robots.txt`, `llms.txt`) upfront even on deep URLs |
| `--revalidate` | `false` | Bypass fresh TTL and send conditional `If-None-Match` / `If-Modified-Since` (`HTTP 304`) |
| `--no-cache` | `false` | Disable cache for this run |
| `--browser-fallback` | `false` | Opt-in headless-browser fallback (`playwright`) triggered strictly when an empty JS shell is detected (refuses CAPTCHA/anti-bot/auth pages) |
| `--extra-url` *(repeatable)* | `[]` | Additional known URL(s) to fetch and optimize together |
| `--format` | `markdown` | Output format: human/LLM-ready `markdown` (with telemetry footer) or full machine-readable `json` |

### Practical Examples

```bash
# Product specifications with explicit facets
uv run aro research "https://www.renault.co.uk/hybrid-cars/clio/specifications.html" \
  --query "What are the engine type, power, gearbox, WLTP MPG, and boot capacity?" \
  --facets "engine,transmission,fuel_consumption,trunk_volume"

# Multi-page research combining two known URLs into one token-budgeted context
uv run aro research "https://www.prusa3d.com/product/original-prusa-mk4s-3d-printer-5/" \
  --extra-url "https://help.prusa3d.com/article/refunds-returns_2286" \
  --query "What is the price, build volume, and return shipping policy?" \
  --max-tokens 2400

# Selective extraction from a 33-page PDF without dumping irrelevant pages
uv run aro research "https://arxiv.org/pdf/2210.03629" \
  --query "Who are the authors and what are the ALFWorld and WebShop results?" \
  --max-tokens 2000

# Machine-readable JSON output for pipelines
uv run aro research "https://blog.cloudflare.com/markdown-for-agents/" \
  --query "What Accept header and response headers are used?" \
  --format json | jq '{strategy: .discovery.preferred_strategy, telemetry: .telemetry | {wire_bytes, decoded_bytes, http_requests, payload_tokens_estimated}}'
```

---

## 3. `aro discover`

Inspects a site's `robots.txt`, `sitemap.xml` (256 KB cap), `llms.txt`, native `Accept: text/markdown` support, and detected REST API shortcuts without downloading full page content.

```bash
uv run aro discover "https://developers.cloudflare.com/workers/platform/limits/"

# Skip sitemap inspection for faster probing
uv run aro discover "https://www.renault.co.uk/hybrid-cars/clio/specifications.html" --no-sitemap
```

---

## 4. `aro cache`

Inspect or clear the local SQLite cache:

```bash
# Show database path, entry count, and stored bytes
uv run aro cache stats

# Clear all cached entries
uv run aro cache clear

# Use a custom cache file
uv run aro --cache-path /tmp/custom_aro.sqlite3 cache stats
```

---

## 5. Python API

```python
from aro import ResearchPipeline

pipeline = ResearchPipeline(
    use_cache=True,
    max_tokens=2600,
    max_followups=1,
    timeout=15.0,
)

# 1. Discovery only
profile, disc_telemetry = pipeline.discover_only(
    "https://developers.cloudflare.com/workers/platform/limits/",
    check_sitemap=False,
)
print(profile.preferred_strategy, profile.supports_markdown_negotiation)

# 2. Full research pipeline
report = pipeline.research(
    url="https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/",
    query="Who are the instructors, what level is the course, and what Python version is used?",
    required_facets=["syllabus_prerequisites"],
)

print(report.optimized_context.markdown)
print("Complete:", report.completeness.is_complete)
print("Wire bytes:", report.telemetry.wire_bytes)
print("Estimated payload tokens:", report.telemetry.payload_tokens_estimated)
print("Warnings:", report.warnings)
```

---

## 6. Troubleshooting

- **Polluted `PYTHONPATH` in agent shells:** Always invoke via `python3 scripts/aro_run.py ...` rather than raw `python3 -m aro.cli`. The runner isolates itself from foreign `PYTHONPATH` and `PYTHONHOME` settings automatically.
- **HTTP `403` / `429` warnings:** The target site enforces bot protection or rate limiting. AI Research Optimizer intentionally does not bypass CAPTCHAs or WAF challenges; switch to an authorized public endpoint or provide an alternate source URL.
- **Missing facts on large multi-topic pages:** Increase `--max-tokens` (e.g., `3500`–`4500`) or split broad prompts into focused queries with explicit `--facets`.
