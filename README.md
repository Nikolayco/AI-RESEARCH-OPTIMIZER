<div align="center">

# AI Research Optimizer

**An intelligent web research optimization engine for AI agents.**

*Research Smarter. Use Less. Know More.*

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](./pyproject.toml)
[![Agent Skills Standard](https://img.shields.io/badge/Agent%20Skills-agentskills.io-6B4FBB.svg)](./SKILL.md)
[![Version](https://img.shields.io/badge/Version-0.1.0-informational.svg)](./pyproject.toml)
[![GitHub last commit](https://img.shields.io/github/last-commit/Nikolayco/AI-RESEARCH-OPTIMIZER)](https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER/commits/main)
[![GitHub issues](https://img.shields.io/github/issues/Nikolayco/AI-RESEARCH-OPTIMIZER)](https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER/issues)

[Architecture](./docs/ARCHITECTURE.md) · [Installation](./docs/INSTALLATION.md) · [Usage](./docs/USAGE.md) · [Benchmarks](./docs/BENCHMARKS.md) · [Platform Guide](./docs/PLATFORM_INTEGRATION.md) · [Türkçe README](./README.tr.md)

</div>

---

AI Research Optimizer (`aro`) is an open-source, local-first Python engine and portable Agent Skill (`SKILL.md`) that helps AI agents research the web with fewer unnecessary prompt tokens, less redundant data processing, structured content extraction, and verifiable source provenance.

Instead of passing raw or full-page HTML dumps into an LLM context window, `aro` discovers lightweight representations first (`Accept: text/markdown`, `llms.txt`, JSON-LD, RSS/Atom, public JSON endpoints), reuses HTTP-cached content (`ETag` / `Last-Modified` / `HTTP 304`), ranks sections by query relevance under a strict token budget, checks facet completeness, and attaches verbatim source quotes.

> **Evidence-First Policy:** Token reduction and network savings depend heavily on target site structure and cache state. All metrics reported below come from raw JSON logs committed in [`benchmarks/results/`](./benchmarks/results/), including cases where savings did **not** occur.

---

## Table of Contents

- [Key Features](#key-features)
- [How It Works](#how-it-works)
- [Architecture](#architecture)
- [Traditional Research vs. Optimized Research](#traditional-research-vs-optimized-research)
- [Installation](#installation)
- [Quick Start](#quick-start)
- [Usage Examples](#usage-examples)
- [Supported Content Formats](#supported-content-formats)
- [Cache Architecture](#cache-architecture)
- [Source Verification](#source-verification)
- [Benchmark Methodology](#benchmark-methodology)
- [Real Benchmark Results](#real-benchmark-results)
- [Supported AI Agent Platforms](#supported-ai-agent-platforms)
- [Project Architecture](#project-architecture)
- [Limitations and Known Issues](#limitations-and-known-issues)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [Security Policy](#security-policy)
- [License](#license)
- [Acknowledgements](#acknowledgements)

---

## Key Features

- **Protocol-Aware Discovery** — Inspects `robots.txt`, `sitemap.xml` (capped at 256 KB), `llms.txt`, native `Accept: text/markdown`, embedded JSON-LD / Schema.org, RSS/Atom feeds, and known public JSON endpoints.
- **Adaptive Smart Fetch** — Negotiates lightweight formats (`text/markdown` → `json` → `html` / `pdf`) over HTTP/2 with Brotli/Gzip, enforces a streaming byte safety cap (default 8 MB), and falls back gracefully on `403`/`406`/`415`/`429` or empty Markdown responses.
- **Multi-Format Extraction** — Extracts main text, Markdown tables, `<dl>` specifications, JSON-LD product/article metadata, per-page PDF chunks, image `alt` metadata (without downloading image binaries), links, and `<track>` subtitle references.
- **HTTP-Native Smart Cache** — Local SQLite cache tracking SHA-256 hashes, `ETag`/`Last-Modified` (`HTTP 304 Not Modified`), adaptive volatility TTLs, section-level change diffs, and privacy filters.
- **Query-Scoped Context Optimizer** — Deduplicates exact and near-duplicate text blocks, ranks sections with bilingual (EN/TR) BM25 + structural boosts under a configurable `tiktoken` budget, and explicitly surfaces price conflicts and caveats.
- **Verifiable Provenance & Completeness Loop** — Attaches canonical URLs, content dates, UTC access timestamps, and verbatim quotes; checks whether requested query facets are present and optionally follows targeted same-domain links when facets are missing.
- **Separate Telemetry Accounting** — Measures compressed wire bytes, decoded bytes, HTTP request counts, `304`/cache reuse, `tiktoken` payload estimates, and ground-truth LLM API usage independently.

---

## How It Works

```mermaid
flowchart LR
    U["User Query + URL + Facets"] --> D["1. Discover & Negotiate\n(Accept: text/markdown, JSON, llms.txt)"]
    D --> C{"2. Smart Cache\nFresh or HTTP 304?"}
    C -- "Cache Hit / 304" --> E["3. Extract Structure\n(Tables, JSON-LD, PDF Pages)"]
    C -- "Cold / Changed" --> F["HTTP/2 Fetch + Fallback"] --> E
    E --> O["4. Optimize Context\n(Dedup, BM25, Token Budget)"]
    O --> G{"5. Facets Complete?"}
    G -- "Missing Facet" --> D
    G -- "Ready" --> V["6. Verified Markdown / JSON\n+ Provenance & Telemetry"]
```

---

## Architecture

AI Research Optimizer separates web research into eight cohesive modules (**Components A–H**):

```mermaid
flowchart TD
    CLI["CLI (aro) / Skill Runner (scripts/aro_run.py)"] --> PIPE["ResearchPipeline (aro/pipeline.py)"]
    PIPE --> A["A. SmartDiscoverer\naro/discovery.py"]
    PIPE --> B["B. SmartFetcher\naro/fetcher.py"]
    B <--> D["D. SmartCache (SQLite)\naro/cache.py"]
    PIPE --> C["C. IntelligentExtractor\naro/extractor.py"]
    PIPE --> E["E. ContextOptimizer\naro/optimizer.py"]
    E --> F["F. Source Verification\naro/verifier.py"]
    PIPE --> G["G. Completeness Check\naro/completeness.py"]
    PIPE --> H["H. TelemetryTracker\naro/telemetry.py"]
```

For module-level internals, data models, and fallback rules, see [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md).

---

## Traditional Research vs. Optimized Research

| Aspect | Traditional Full-Page Web Fetch | AI Research Optimizer (`aro`) |
| :--- | :--- | :--- |
| **HTTP Request Format** | Always requests full HTML (`Accept: text/html`) | Negotiates `Accept: text/markdown`, JSON APIs, or `llms.txt` first; falls back to HTML/PDF |
| **Context Passed to LLM** | Full page or naive HTML-to-Markdown dump (boilerplate, navigation, unrelated sections) | Deduplicated, query-ranked sections packed within a configurable `tiktoken` budget |
| **Structured Data** | `<script>` tags stripped, discarding JSON-LD prices/dates/specs | Extracts JSON-LD, `<dl>` specs, info panels, and Markdown tables before stripping scripts |
| **PDF Handling** | Dumps entire multi-page PDF text into prompt | Parses page-by-page, anchors Page 1 (Title/Abstract), and selects only query-relevant pages |
| **Repeat Visits** | Re-downloads full response body on every request | Reuses fresh SQLite cache (`0 B`) or sends `If-None-Match`/`If-Modified-Since` for `HTTP 304` |
| **Missing Information** | Silently omits facts located on linked spec/policy pages | Checks required facets and optionally fetches targeted same-domain sub-pages |
| **Source Provenance** | Single URL at best, no quote verification | Canonical URL, published/modified/accessed timestamps, extraction method, and verbatim quotes |

---

## Installation

### Prerequisites

- **Python 3.11+** (tested on Python 3.13.5)
- **[`uv`](https://docs.astral.sh/uv/)** (recommended) or a standard Python virtual environment

### Clone & Install

```bash
git clone https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER.git
cd AI-RESEARCH-OPTIMIZER
uv sync
```

### Install as an Agent Skill

```bash
# Install for all supported agent platforms
python3 scripts/install.py --platforms all

# Or select specific platform(s)
python3 scripts/install.py --platforms antigravity claude-code codex opencode hermes openclaw

# Or install into any custom SKILL.md directory
python3 scripts/install.py --target /path/to/your-agent/skills/ai-research-optimizer
```

See [docs/INSTALLATION.md](./docs/INSTALLATION.md) for workspace-scoped installs, verification commands, and virtual environment notes.

---

## Quick Start

Run an optimized research query with required facets:

```bash
uv run aro research "https://www.renault.co.uk/hybrid-cars/clio/specifications.html" \
  --query "What are the engine options, gearbox, fuel consumption, and boot capacity?" \
  --facets "engine,transmission,fuel_consumption,trunk_volume"
```

Discover a site's cheapest access paths before fetching:

```bash
uv run aro discover "https://developers.cloudflare.com/workers/platform/limits/"
```

Verify your installation and run automated tests:

```bash
uv run pytest -v
python3 scripts/verify_platforms.py
```

---

## Usage Examples

### CLI Examples

```bash
# 1. Token-budgeted research with JSON telemetry output
uv run aro research "https://developers.cloudflare.com/workers/platform/limits/" \
  --query "Compare Free vs Paid CPU time, memory, and subrequest limits" \
  --facets "limits,specifications" \
  --max-tokens 2000 \
  --format json

# 2. Force conditional HTTP 304 revalidation and change diffing
uv run aro research "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/" \
  --query "Who are the instructors and what programming language is used?" \
  --revalidate

# 3. Portable skill runner (auto-selects project .venv & isolates polluted PYTHONPATH)
python3 scripts/aro_run.py research "https://arxiv.org/pdf/2210.03629" \
  --query "Who are the authors and what are the ALFWorld and WebShop results?" \
  --max-tokens 2200

# 4. Inspect or clear the local SQLite cache
uv run aro cache stats
uv run aro cache clear
```

### Python API Example

```python
from aro import ResearchPipeline

pipeline = ResearchPipeline(use_cache=True, max_tokens=2400, max_followups=1)
report = pipeline.research(
    url="https://blog.cloudflare.com/markdown-for-agents/",
    query="What Accept header triggers Markdown for Agents and what response headers are returned?",
    required_facets=["specifications"],
)

print(report.optimized_context.markdown)
print(
    f"Strategy={report.discovery.preferred_strategy} | "
    f"Wire={report.telemetry.wire_bytes:,} B | "
    f"Payload tokens (est)={report.telemetry.payload_tokens_estimated:,}"
)
```

For full CLI flags, `--extra-url`, `--full-discovery`, and JSON output schemas, see [docs/USAGE.md](./docs/USAGE.md).

---

## Supported Content Formats

| Format | Detection Mechanism | Extraction Strategy |
| :--- | :--- | :--- |
| **Native Markdown** | `Content-Type: text/markdown` / `.md` | YAML frontmatter metadata parsing + heading-aware section splitting |
| **`llms.txt` Index** | `/llms.txt` (verified non-HTML) | Extracts structured `[Title](URL): Description` routing links |
| **JSON / REST APIs** | `Content-Type: application/json`, Shopify `/products/*.json`, `<link type="application/json">` | Specialized product/variant Markdown tables + structured JSON chunks |
| **RSS / Atom Feeds** | `application/rss+xml`, `application/atom+xml`, `<rss>` / `<feed>` | Entry titles, publication dates, canonical links, and cleaned summaries |
| **HTML Pages** | `text/html` | JSON-LD distillation + `<dl>` specs + info panels + Markdown tables + Trafilatura main content + image `alt` & `<track>` subtitle metadata |
| **PDF Documents** | `application/pdf` / `%PDF-` signature | Page-by-page `pypdf` extraction with `#page=N` provenance and Page 1 abstract anchoring |

---

## Cache Architecture

Implemented in [`aro/cache.py`](./aro/cache.py) (default path: `~/.cache/ai-research-optimizer/cache.sqlite3`):

- **Fresh Local Hit:** Serves cached content immediately when within TTL (`0` HTTP requests, `0` wire bytes).
- **Conditional Revalidation (`HTTP 304`):** When expired or invoked with `--revalidate`, sends `If-None-Match` (`ETag`) and `If-Modified-Since` (`Last-Modified`). A `304 Not Modified` refreshes the entry with `0` body bytes transferred.
- **Delta Change Detection:** Tracks SHA-256 content hashes. When a page mutates, computes section-level block diffs and tags modified sections as `*(UPDATED)*`.
- **Adaptive Volatility TTL:** Uses `Cache-Control: max-age` when present; otherwise assigns category defaults (news: 15 min, pricing/e-commerce: 30 min, default: 1 hr, docs: 12 hr, PDF: 24 hr) and shortens TTL automatically on pages observed to change frequently.
- **Privacy Guards:** Refuses to persist responses with `Cache-Control: private` or `no-store`, requests containing `Authorization` or `Cookie` headers, or URLs matching sensitive paths (`/login`, `/auth`, `/account`, `/checkout`, `/billing`, `/admin`, `/invoice`, etc.).

---

## Source Verification

Every kept evidence section in the output is backed by [`aro/verifier.py`](./aro/verifier.py):

- **Canonical & Final URL** (including `#page=N` anchors for PDFs)
- **Content Published Date** (from JSON-LD `datePublished`, HTML `<meta>`, `<time>`, YAML frontmatter, or PDF metadata)
- **Last Modified Date** (from `dateModified` or HTTP `Last-Modified`)
- **UTC Access Timestamp** (ISO-8601)
- **Extraction Method** (`markdown_negotiated`, `html_clean+jsonld`, `pdf_selective`, `json_api`, `rss_atom`, etc.)
- **Verbatim Evidence Quote** selected from the source text matching query terms

Observed multi-value conflicts (such as differing JSON-LD vs. table prices on e-commerce pages) and uncertainty statements (`may vary`, `starting from`, `subject to change`) are preserved explicitly rather than silently smoothed over.

---

## Benchmark Methodology

Full methodology, site definitions, and raw logs live in [docs/BENCHMARKS.md](./docs/BENCHMARKS.md) and [`benchmarks/`](./benchmarks/).

- **Test Environment:** Linux (`x86_64`), Python 3.13.5, `uv` environment, live outbound HTTPS requests on 2026-12-03.
- **Model & API Accounting:** `Claude Haiku` (`claude --model haiku --output-format json`) invoked identically for Test A and Test B with the exact same system prompt, no MCP servers, and `--max-turns 1`.
- **Corpus:** **10 public websites** across 10 sectors (Automotive/Renault UK, E-commerce/Prusa3D, Tech/Cloudflare Blog, News/BBC, Corporate/Siemens, Product Catalog/Apple MacBook Air, Technical Docs/Cloudflare Workers, Education/MIT OCW, Cloud Service/DigitalOcean, and a 33-page arXiv PDF), **30 fixed questions** (3 per site), and **75 pre-defined verifiable ground-truth facts** ([`benchmarks/sites.json`](./benchmarks/sites.json)).
- **Baseline (Test A — Normal Fetch):** Standard browser-like `Accept: text/html` HTTP GET (no Markdown negotiation, no JSON-LD extraction, no cache, no query-aware pruning, no selective PDF paging) converting the full `<body>` via `markdownify` (or full PDF text dump) capped at 120,000 characters.
- **Candidate (Test B — AI Research Optimizer):** Full `ResearchPipeline` under **equal cold-cache conditions** (empty SQLite cache per site), `max_tokens=2600`, `max_followups=1`.
- **Critical Metric Distinction:** **Token savings and network bandwidth savings are independent metrics.** On HTML-only websites that do not support `Accept: text/markdown` or a JSON API, cold-cache network wire bytes are identical (`0%` change); token savings come from local boilerplate stripping and query-scoped context pruning, while bandwidth savings occur on Markdown-capable origins and repeat visits (cache / `HTTP 304`).
- **Known Methodological Caveats (Disclosed Transparently):**
  - The 10-site A/B run is a **single cold-cache pass per site** (repeated multi-run variance testing is planned for V0.2).
  - Accuracy is evaluated by a **rule-based normalized pattern scorer** applied identically to A and B; no independent human grading pass has been completed yet.
  - On one site (Prusa MK4S), the Completeness Check fetched one additional sub-page (`help.prusa3d.com/article/refunds-returns_2286`, +176 KB) that Test A did not fetch.
  - Raw session `api_cost_usd` in Claude Code reflects server-side prompt-cache read/write pricing differences across sequential turns; therefore, both raw `api_cost_usd` and apples-to-apples list-price cost (`$1/$5 per 1M` tokens) are reported separately.

---

## Real Benchmark Results

Source data: [`benchmarks/results/ab_benchmark_results.json`](./benchmarks/results/ab_benchmark_results.json) and [`benchmarks/results/advanced_tests_results.json`](./benchmarks/results/advanced_tests_results.json).

### 10-Site Cold-Cache Aggregate (Test A vs. Test B)

| Metric (10-Site Total, Cold Cache) | Measurement Type | Normal Fetch (Test A) | AI Research Optimizer (Test B) | Delta |
| :--- | :--- | ---: | ---: | :---: |
| **Measured API Prompt Tokens** | Real `Claude Haiku` API usage | 189,743 | **64,471** | **-66.02%** |
| **Measured API Completion Tokens** | Real `Claude Haiku` API usage | 11,981 | **10,961** | **-8.51%** |
| **Estimated Content Payload Tokens** | `tiktoken` (`cl100k_base`) | 107,253 | **26,761** | **-75.05%** |
| **List-Price API Cost (`$1/$5` per 1M)** | Computed from real API tokens | $0.2496 | **$0.1193** | **-52.22%** |
| **Raw Session `api_cost_usd`** | CLI session billing (incl. prompt-cache R/W) | $0.0137 | $0.0184 | +34.5%* |
| **Network Wire Data Transfer** | Compressed HTTP wire bytes | 1,114.6 KB | 1,210.0 KB | +8.56%† |
| **Network Decoded Data Transfer** | Uncompressed response bytes | 3,959.5 KB | 4,576.8 KB | +15.59%† |
| **HTTP Requests** | Count | 10 | 18 | +8 |
| **Total End-to-End Duration** | Network + local processing + LLM | 91.84 s | **89.88 s** | **-2.13%** |
| **Factual Accuracy (75 facts)** | Normalized rule-based rubric | 69/75 (92.00%) | **73/75 (97.33%)** | **+5.33 pp** |
| **Source URL Citation Accuracy** | Exact target URL match | 100.0% | 100.0% | 0.0 pp |

*\*Session `api_cost_usd` was lower for Test A solely because repeated system-prompt prefixes hit Claude's prompt-cache read discount while fresh Test B payloads triggered cache-creation writes. See [docs/BENCHMARKS.md](./docs/BENCHMARKS.md).*  
*†Cold wire bytes dropped **-88.7%** on Cloudflare Blog (`54.5 KB → 6.2 KB`), **-77.6%** on Cloudflare Workers (`40.3 KB → 9.0 KB`), and **-11.4%** on Siemens (`16.2 KB → 14.4 KB`, where accuracy rose from `28.6%` to `85.7%` because Siemens' HTML fallback is a JS shell). Total cold wire bytes were higher solely due to 1 extra follow-up policy page on Prusa (+176 KB).*

![Overall Cold-Cache Impact](./benchmarks/results/charts/04_overall_savings_summary.png)
![Token Comparison per Site](./benchmarks/results/charts/01_token_comparison.png)

### V0.2 Repeated Validation Highlights (5× Trials × 10 Sites, Equal-Scope Parity)

Full methodology, cold vs. warm vs. HTTP 304 statistics (mean/median/min/max), CPU/memory telemetry, structured judge audit, and live agent execution tests are published in [docs/V02_VALIDATION_REPORT.md](./docs/V02_VALIDATION_REPORT.md) (`benchmarks/results/v0.2/`):

- **Network Wire Transfer vs. Equal-Scope Parity (5× mean):** Cold **`-6.34%`** (`1,296.6 KB → 1,214.4 KB`), Warm Local Cache **`-70.71%`** (`379.7 KB`, 7/10 sites `0 B`; 3/10 honor `Cache-Control: private/no-store`), Forced HTTP 304 Revalidation **`-60.70%`** (`509.6 KB`).
- **Content Payload Tokens (`tiktoken`):** **`-76.96%`** (`116,527 → 26,847`).
- **Local Resource Footprint (5× mean):** Pipeline wall time **`-25.96%`** cold / **`-34.04%`** warm; Python CPU time **`-31.42%`** cold; peak Python heap memory **`-17.50%`** cold.
- **Multi-Layer Accuracy:** Rule-based accuracy **`89.33% → 98.67%`** (`74/75` facts, `+9.33 pp`; 9/10 sites `100%`). Independent structured judge (30 questions): Normal Parity `24 correct / 6 partial / 7 errors` vs. ARO V0.2 **`28 correct / 2 partial / 0 errors`**.
- **Real End-to-End Agent Tests:** Confirmed live script invocation (`aro_run.py`), SQLite cache side-effect, and `5/5` factual accuracy on **OpenAI Codex** and **Google Antigravity** (`Claude Code` was quota-blocked during the run window and is reported honestly in [`real_agent_tests.json`](./benchmarks/results/v0.2/real_agent_tests.json)).

### Repeat-Visit Cache & Advanced Edge-Case Suite (10/10 Passed)

- **Live Repeat Visit (`ocw.mit.edu`):** Cold fetch `10,218 B` (`517.7 ms`) → Warm local cache **`0 B`** (`133.3 ms`, `-74.3%` time) → Forced live **`HTTP 304 Not Modified`** **`0 B`** body (`195.4 ms`, `-62.3%` time).
- **Large Page (`RFC 9110`, 1.18 MB HTML):** `376,166 → 2,357` estimated tokens (`-99.37%`).
- **33-Page PDF (`arXiv:2210.03629`, 633 KB):** `33,604 → 1,796` estimated tokens (`-94.66%`), keeping 2 of 32 extracted pages with Page 1 abstract anchored.
- **Image-Heavy Page (`Wikimedia Commons`):** `1` HTTP request, `0` binary image downloads, `-98.23%` tokens.
- **Resilience:** Corrupted `sitemap.xml` fallback, mutated page SHA-256 delta detection, non-Markdown HTML fallback (`Renault UK`), honest `403`/`429` block reporting (`frame.work`, `store.arduino.cc`), and hard timeout abort all passed (`10/10`).

See per-site tables and all four charts in [docs/BENCHMARKS.md](./docs/BENCHMARKS.md).

---

## Supported AI Agent Platforms

AI Research Optimizer uses a shared open-standard `SKILL.md`, shared Python engine (`aro/`), portable runner (`scripts/aro_run.py`), and minimal platform adapters:

| Platform | Global Skill Path | Adapter / Metadata | Verification Status |
| :--- | :--- | :--- | :--- |
| **Google Antigravity** | `~/.agents/skills/ai-research-optimizer/` | [`adapters/antigravity/skills.json`](./adapters/antigravity/skills.json) | Live CLI skill discovery verified (`agy 1.5.23`, copy mode) |
| **Anthropic Claude Code** | `~/.claude/skills/ai-research-optimizer/` | [`adapters/claude-code/SKILL.claude.md`](./adapters/claude-code/SKILL.claude.md) | Live CLI skill discovery verified (`claude 2.1.334`) |
| **OpenAI Codex** | `~/.codex/skills/ai-research-optimizer/` | [`agents/openai.yaml`](./agents/openai.yaml) | Live CLI skill discovery verified (`codex-cli 0.146.0`) |
| **OpenCode** | `~/.config/opencode/skills/ai-research-optimizer/` | Standard `SKILL.md` | Installer + staged runner verified |
| **Hermes** | `~/.hermes/skills/ai-research-optimizer/` | Standard `SKILL.md` (or plugin symlink) | Installer + staged runner verified |
| **OpenClaw** | `~/.openclaw/skills/ai-research-optimizer/` | Standard `SKILL.md` (also scans `~/.agents/skills/`) | Installer + staged runner verified |

> **Verification Transparency:** Live CLI discovery tests ([`platform_live_verification.json`](./benchmarks/results/platform_live_verification.json)) verified that Antigravity, Claude Code, and Codex discover the installed skill in a clean workspace, and `scripts/verify_platforms.py` verified staged installation + `aro_run.py` execution across all 6 targets. Automated end-to-end agent tool-invocation benchmarks across all runtimes are planned for V0.2/V0.4.

---

## Project Architecture

```text
AI-RESEARCH-OPTIMIZER/
├── SKILL.md                      # Open-standard Agent Skill definition (agentskills.io)
├── agents/openai.yaml            # OpenAI Codex UI & prompt metadata
├── adapters/                     # Platform-specific adapters (Antigravity, Claude Code, Codex)
├── aro/                          # Core Python engine (Components A–H)
│   ├── discovery.py              # A. Smart Discovery
│   ├── fetcher.py                # B. Smart Fetch & HTTP fallback chain
│   ├── extractor.py              # C. Multi-format Intelligent Extraction
│   ├── cache.py                  # D. SQLite Smart Cache (ETag/304, delta diff, privacy guard)
│   ├── optimizer.py              # E. Context Optimizer (dedup, BM25, budget, conflicts)
│   ├── verifier.py               # F. Source Verification & verbatim quotes
│   ├── completeness.py           # G. Facet Completeness Check & follow-up selector
│   ├── telemetry.py              # H. Token, byte, CPU, and peak-memory telemetry
│   ├── browser_fallback.py       # Optional Playwright fallback gated to empty JS shells
│   ├── evaluator.py              # Multi-layer rule + blind pairwise LLM judge + human rubric
│   ├── mcp_server.py             # Thin zero-dependency JSON-RPC 2.0 stdio MCP server
│   ├── py.typed                  # PEP 561 typed package marker
│   ├── pipeline.py               # End-to-end orchestrator
│   ├── models.py                 # Dataclasses
│   └── cli.py                    # `aro` CLI entry point (`discover`, `research`, `cache`, `mcp`)
├── scripts/                      # Portable runner (`aro_run.py`), installer, link & platform verifiers
├── references/                   # Progressive-disclosure technical references for agents
├── benchmarks/                   # Versioned benchmark archive (`v0.1`–`v0.4`), charts, raw JSON/CSV
├── tests/                        # Automated pytest suite (20 tests + PYTHONPATH isolation)
├── examples/                     # Sample research task definitions
└── docs/                         # Architecture, benchmarks, installation, usage, platform guides
```

---

## Limitations and Known Issues

- **Headless Browser / JS Execution (Opt-In Only):** By default, ARO stays lightweight with pure HTTP extraction and warns when an empty client-side JS shell is detected. Pass `--browser-fallback` (with optional `playwright` installed) to enable headless rendering strictly for empty JS shells — anti-bot, CAPTCHA, and login walls are always refused.
- **No Anti-Bot or CAPTCHA Bypass:** Sites enforcing WAF blocks or rate limits (`403`/`429`) are reported honestly without attempting circumvention.
- **Scanned Image-Only PDFs:** `pypdf` extracts embedded text layers only; scanned documents require external OCR.
- **Cold-Cache Bandwidth on HTML-Only Origins:** When a server exposes only a single HTML representation, first-visit wire bytes cannot be reduced; bandwidth savings come from `text/markdown`/API origins and repeat-visit caching (`0 B` / `HTTP 304`).
- **Live-Web Benchmark Drift:** Static keyword rubrics decay when live websites update published figures (observed in V0.2 when Siemens updated its sustainability figure from `694 Mt` to `972 Mt CO₂e`). Independent human scoring columns remain blank in [`human_eval_rubric.csv`](./benchmarks/results/v0.2/human_eval_rubric.csv) for external reviewers.

---

## Roadmap

### V0.1 — Initial Implementation and Benchmark *(Completed)*
- [x] Core A–H optimization pipeline (`aro/`) and `aro` CLI
- [x] Portable `SKILL.md` + `scripts/aro_run.py` with `PYTHONPATH` isolation
- [x] Platform adapters and installer (`Antigravity`, `Claude Code`, `Codex`, `OpenCode`, `Hermes`, `OpenClaw`, `--target`)
- [x] Initial 10-site A/B benchmark, 10 advanced edge-case tests, and automated `pytest` suite (9/9)

### V0.2 — Improved Benchmark Reliability and Repeated Testing *(Completed)*
- [x] 5× repeated trials per site with mean, median, min, and max statistics (cold vs. warm cache vs. HTTP 304)
- [x] Equal-scope parity baseline when follow-up pages are fetched
- [x] CPU time and peak memory telemetry alongside network and token metrics
- [x] Fix short KPI stat card retention and corporate-metric price-conflict false positives
- [x] Multi-layer accuracy evaluation (rule-based + blind structured judge + blank human evaluation rubric CSV) and live end-to-end agent tests ([docs/V02_VALIDATION_REPORT.md](./docs/V02_VALIDATION_REPORT.md))

### V0.3 — Better Content Completeness and Semantic Verification *(Completed)*
- [x] Multi-layer accuracy evaluation combining rule checks, position-bias-mitigated blind pairwise LLM-as-a-Judge auditing, and blinded human evaluation rubrics (`aro/evaluator.py`, `benchmarks/results/v0.3/`)
- [x] Optional headless-browser fallback strictly gated to empty JS-shell detection (`aro/browser_fallback.py`, `--browser-fallback`, with hard anti-bot/CAPTCHA refusal)
- [x] Improved multi-question balanced section packing (`split_subquestions` in `aro/optimizer.py`) and layout-aware PDF table parsing (`extract_pdf_tables` in `aro/extractor.py`)

### V0.4 — Improved Agent Platform Integrations *(Completed)*
- [x] Automated end-to-end live agent execution tests (`benchmarks/run_real_agent_tests.py`, [`benchmarks/results/v0.4/real_agent_tests.json`](./benchmarks/results/v0.4/real_agent_tests.json)) — **3/3 PASS** (`5/5` facts + cache side-effect verified) across **Claude Code**, **OpenAI Codex**, and **Google Antigravity** (OpenCode harness included; local run hit OpenCode free-tier quota limit)
- [x] Optional thin zero-dependency stdio MCP wrapper (`aro/mcp_server.py`, `aro-mcp` / `aro mcp`) exposing `aro_discover`, `aro_research`, and `aro_cache_stats`

### V1.0 — Stable, Documented, Production-Ready Release *(Ready for Tag & PyPI Publish)*
- [x] Stable public Python API (`aro.__all__`, `aro/py.typed`), `v1.0.0` release, and Semantic Versioning 2.0.0 guarantees ([docs/API_STABILITY.md](./docs/API_STABILITY.md), [CHANGELOG.md](./CHANGELOG.md))
- [x] Continuous Integration (`pytest`, `ruff`, link checks via `scripts/check_links.py`, `uv build`) in [`.github/workflows/ci.yml`](./.github/workflows/ci.yml)
- [x] PyPI wheel/sdist packaging verified locally (`uv build`), Trusted Publisher OIDC workflow ready in [`.github/workflows/publish.yml`](./.github/workflows/publish.yml) (publishes `pip install ai-research-optimizer` on `v*` tag push), and versioned benchmark archive ([benchmarks/ARCHIVE.md](./benchmarks/ARCHIVE.md))

---

## Contributing

Contributions are welcome — especially new format extractors, benchmark datasets, platform adapter tests, and bug fixes. Please read [CONTRIBUTING.md](./CONTRIBUTING.md) before opening a pull request.

---

## Security Policy

AI Research Optimizer makes outbound HTTP/HTTPS requests and maintains a local SQLite cache with built-in privacy guards. For vulnerability disclosure instructions and security boundaries, see [SECURITY.md](./SECURITY.md).

---

## License

This project is licensed under the **MIT License** — see [LICENSE](./LICENSE) for details.

---

## Acknowledgements

AI Research Optimizer builds on open web standards and open-source Python tooling:

- **Open Standards:** [Agent Skills (`agentskills.io`)](https://agentskills.io/), [HTTP Semantics (RFC 9110)](https://www.rfc-editor.org/rfc/rfc9110.html), [`llms.txt`](https://llmstxt.org/), Schema.org / JSON-LD, and `Accept: text/markdown` content negotiation.
- **Core Libraries:** [`httpx`](https://www.python-httpx.org/), [`BeautifulSoup4`](https://www.crummy.com/software/BeautifulSoup/), [`lxml`](https://lxml.de/), [`Trafilatura`](https://trafilatura.readthedocs.io/), [`pypdf`](https://pypdf.readthedocs.io/), [`tiktoken`](https://github.com/openai/tiktoken), [`matplotlib`](https://matplotlib.org/), [`pytest`](https://docs.pytest.org/), and [`uv`](https://docs.astral.sh/uv/).
