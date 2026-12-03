# AI Research Optimizer

**Local-First Web Research Skill & Context Optimizer for AI Agents**

[Türkçe README](./README.tr.md) | [Performance Report (TR)](./docs/PERFORMANCE_REPORT.md) | [Installation](./docs/INSTALLATION.md) | [Platform Integration](./docs/PLATFORM_INTEGRATION.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-green.svg)](https://www.python.org/)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-agentskills.io-purple.svg)](./SKILL.md)

AI Research Optimizer is an open-source, local-first Python tool and `SKILL.md` package designed to reduce prompt token usage and redundant web transfers during agentic web research while keeping extracted facts verifiable.

---

## What It Does

- **Discovery (`aro/discovery.py`)**: Inspects `robots.txt`, `sitemap.xml` (256 KB stream cap), `llms.txt`, native `Accept: text/markdown`, JSON-LD / Schema.org, RSS/Atom feeds, and public JSON endpoints.
- **Content Negotiation & Fetch (`aro/fetcher.py`)**: Requests lightweight formats first (`text/markdown` → `json` → `html`/`pdf`) over HTTP/2 with Brotli/Gzip and automatic fallbacks.
- **Structured Extraction (`aro/extractor.py`)**: Extracts main content, Markdown tables, `<dl>` specification lists, JSON-LD metadata, per-page PDF sections, image `alt` metadata, links, and `<track>` subtitle references.
- **HTTP-Aware Cache (`aro/cache.py`)**: Local SQLite cache using SHA-256 hashes, `ETag`/`Last-Modified` (`HTTP 304 Not Modified`), adaptive TTL, section-level diffs, and privacy filters (skips `private`/`no-store`, auth/cookie requests, and sensitive URL paths).
- **Context Optimizer (`aro/optimizer.py`)**: Deduplicates repeated blocks, ranks sections by query relevance under a configurable token budget (`tiktoken`), and preserves observed value conflicts and caveats.
- **Source Verification & Completeness (`aro/verifier.py`, `aro/completeness.py`)**: Attaches source URLs, dates, and verbatim quotes, and checks whether all requested facets are covered (with optional targeted follow-up links on the same domain).
- **Telemetry (`aro/telemetry.py`)**: Reports wire bytes, decoded bytes, HTTP requests, `304`/cache reuse, `tiktoken` estimates, and optional LLM API usage separately.

---

## Benchmark Summary (10 Websites, 30 Questions)

Tested locally across 10 public websites (Automotive, E-commerce, Tech, News, Corporate, Product Catalog, Technical Docs, Education, Cloud Service, and a 33-page arXiv PDF) comparing a plain full-page HTML-to-Markdown fetch against AI Research Optimizer under equal cold-cache conditions using the same model (`Claude Haiku`):

| Metric (10-Site Cold-Cache Total) | Baseline Fetch | AI Research Optimizer | Delta |
| :--- | ---: | ---: | :---: |
| **Payload Tokens (`tiktoken`)** | 107,253 | 26,761 | -75.05% |
| **API Prompt Tokens (`Claude Haiku`)** | 189,743 | 64,471 | -66.02% |
| **API Completion Tokens** | 11,981 | 10,961 | -8.51% |
| **Factual Accuracy (75 facts)** | 69/75 (92.0%) | 73/75 (97.3%) | +5.3 pp |
| **Total Latency (Cold Cache)** | 91.84 s | 89.88 s | -2.13% |
| **Wire Transfer (Cold Cache)** | 1,114.6 KB | 1,210.0 KB* | +8.56%* |
| **Repeat Visit / HTTP 304 (MIT OCW)** | 10.2 KB / 518 ms | 0 B / 133–195 ms | -100% body bytes |

*\*Note: Native `Accept: text/markdown` reduced cold wire bytes by up to 88.7% on supported sites, while one follow-up sub-page fetch on the e-commerce test case added +176 KB cold wire traffic. See [docs/PERFORMANCE_REPORT.md](./docs/PERFORMANCE_REPORT.md) for per-site logs, limitations, and charts.*

![Overall Summary](./benchmarks/results/charts/04_overall_savings_summary.png)

---

## Quick Start

```bash
git clone https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER.git
cd AI-RESEARCH-OPTIMIZER
uv sync

# Research a URL with required facets
uv run aro research "https://www.renault.co.uk/hybrid-cars/clio/specifications.html" \
  --query "What are the engine options, gearbox, fuel consumption, and boot capacity?" \
  --facets "engine,transmission,fuel_consumption,trunk_volume"

# Inspect a site's available formats first
uv run aro discover "https://developers.cloudflare.com/workers/platform/limits/"

# Revalidate cached content with HTTP 304 / diff check
uv run aro research "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/" \
  --query "Who are the instructors and what language is taught?" --revalidate
```

---

## Supported Agent Platforms

Because this project follows the open `SKILL.md` (`agentskills.io`) format, it can be installed on any compatible agent runtime:

```bash
# Install for all supported platforms at once
python3 scripts/install.py --platforms all

# Or select specific platform(s)
python3 scripts/install.py --platforms antigravity claude-code codex opencode hermes openclaw

# Or install to any custom SKILL.md directory
python3 scripts/install.py --target /path/to/your-agent/skills/ai-research-optimizer

# Verify setup
python3 scripts/verify_platforms.py
```

| Platform | Default Global Path |
| :--- | :--- |
| Google Antigravity | `~/.agents/skills/ai-research-optimizer/` |
| Anthropic Claude Code | `~/.claude/skills/ai-research-optimizer/` |
| OpenAI Codex | `~/.codex/skills/ai-research-optimizer/` |
| OpenCode | `~/.config/opencode/skills/ai-research-optimizer/` |
| Hermes | `~/.hermes/skills/ai-research-optimizer/` |
| OpenClaw | `~/.openclaw/skills/ai-research-optimizer/` *(also discovers `~/.agents/skills/`)* |

> **Note for OpenClaw:** After installing into `~/.openclaw/skills/`, run `openclaw gateway restart` if your gateway is already running.
> **Note for Hermes:** Also works when cloned under `~/.hermes/plugins/ai-research-optimizer` and symlinked into `~/.hermes/skills/ai-research-optimizer`.

---

## Tests & Reproducibility

```bash
uv run pytest -v
uv run python benchmarks/run_benchmark.py
uv run python benchmarks/run_advanced_tests.py
uv run python benchmarks/plot_results.py
```

## Limitations

- Does not run a headless browser; purely client-side JavaScript pages without SSR, JSON-LD, or Markdown endpoints may return incomplete content.
- Does not bypass CAPTCHAs, login walls, or rate limits (`403`/`429` responses are reported as-is).
- Image-only scanned PDFs without embedded text require external OCR.

## License

[MIT](./LICENSE)
