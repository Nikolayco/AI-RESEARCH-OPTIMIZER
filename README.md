# 🚀 AI Research Optimizer

**Universal Low-Cost, High-Accuracy Web Research Skill for AI Agents**

[🇹🇷 Türkçe README için buraya tıklayın (README.tr.md)](./README.tr.md) | [📊 Full Benchmark Report (TR)](./docs/PERFORMANCE_REPORT.md) | [⚙️ Installation](./docs/INSTALLATION.md) | [🔌 Platform Integration](./docs/PLATFORM_INTEGRATION.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-green.svg)](https://www.python.org/)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-agentskills.io-purple.svg)](./SKILL.md)
[![Platforms](https://img.shields.io/badge/Platforms-Antigravity%20%7C%20Codex%20%7C%20Claude%20Code-orange.svg)](#supported-ai-agent-platforms)

> **Core Principle:** Achieve the highest factual accuracy with the minimum necessary transferred bytes and prompt tokens — **without missing important information**.

**AI Research Optimizer** is a **local-first, zero-API-key** web research engine and portable Agent Skill verified live across **Google Antigravity**, **OpenAI Codex**, and **Anthropic Claude Code**.

---

## 📊 Proven Benchmark Results (10 Real Websites, 30 Questions, 75 Facts)

Benchmarked head-to-head against a standard `mcp-server-fetch`-style baseline using the **exact same LLM (`Claude Haiku` real API usage records)** under **equal cold-cache conditions** across 10 sectors (Automotive/Renault, E-commerce/Prusa, Tech/Cloudflare, News/BBC, Corporate/Siemens, Catalog/Apple, Docs/Cloudflare Workers, Education/MIT OCW, Cloud Service/DigitalOcean, Academic PDF/arXiv):

| Metric (10-Site Cold-Cache Total) | Normal Fetch (Test A) | AI Research Optimizer (Test B) | Improvement |
| :--- | ---: | ---: | :---: |
| **Research Payload Tokens (`tiktoken`)** | 107,253 | **26,761** | **-75.05% (4.01× less)** |
| **Ground-Truth API Prompt Tokens (`Claude Haiku`)** | 189,743 | **64,471** | **-66.02%** |
| **Ground-Truth API Completion Tokens** | 11,981 | **10,961** | **-8.51%** |
| **List-Price API Cost ($1/$5 per 1M)** | $0.2496 | **$0.1193** | **-52.22%** |
| **Independent Factual Accuracy (75 facts)** | 69/75 (92.0%) | **73/75 (97.33%)** | **+5.33 pp higher** |
| **Total Wall-Clock Latency (Cold Cache)** | 91.84 s | **89.88 s** | **-2.13% faster** |
| **Repeat Visit / Live HTTP 304 (MIT OCW)** | 10.2 KB / 518 ms | **0 B / 133–195 ms** | **-100% body bytes, -62% to -74% latency** |
| **Advanced Resilience Suite (10 edge cases)** | — | **10 / 10 passed** | RFC 9110 (-99.4% tokens), 33p PDF (-94.7%), 403/429, broken sitemap, slow server |

![Overall Savings Summary](./benchmarks/results/charts/04_overall_savings_summary.png)
![Token Comparison](./benchmarks/results/charts/01_token_comparison.png)

> **Honest Caveat:** Cold-cache wire bytes dropped **-88.7%** on Cloudflare Blog and **-77.6%** on Cloudflare Workers (`Accept: text/markdown`), and **-11.4%** on Siemens (while jumping accuracy from **28.6% → 85.7%** because Siemens' normal HTML is a JS shell!). Across all 10 sites cold, total wire bytes were +8.6% solely because the Completeness Check fetched 1 extra targeted warranty/returns page on Prusa (+176 KB) — yet prompt tokens on Prusa still dropped **-73.5%** and a real live price conflict (`$929` JSON-LD vs `$999/$729` table) was caught and surfaced!

---

## 🧩 8-Component Architecture (A–H)

1. **A. Smart Discovery (`aro/discovery.py`)** — Checks `robots.txt`, `sitemap.xml` (256 KB safety cap), `llms.txt`, native `Accept: text/markdown`, JSON-LD / Schema.org, RSS/Atom, and zero-auth REST APIs (Shopify `.json`, arXiv Atom API, GitHub API, WordPress `wp-json`).
2. **B. Smart Fetch (`aro/fetcher.py`)** — Adaptive content negotiation (`text/markdown` → `json` → `html`/`pdf`), HTTP/2 + Brotli/Gzip, streaming size cap, automatic fallback chain.
3. **C. Intelligent Extraction (`aro/extractor.py`)** — Clean text (Trafilatura + BeautifulSoup), Markdown tables, `<dl>` specs, JSON-LD distillation, selective page-by-page PDF extraction, image `alt` metadata (zero binary image downloads), links, and `<track>` video subtitles.
4. **D. Smart Cache (`aro/cache.py`)** — SQLite cache with SHA-256 hashes, `ETag`/`Last-Modified` (`HTTP 304 Not Modified`), adaptive volatility TTL, section-level delta diffing, and strict privacy guards (never persists `private`/`no-store`, auth/cookie headers, or sensitive URLs).
5. **E. Context Optimizer (`aro/optimizer.py`)** — Exact + shingle deduplication, boilerplate removal, bilingual (EN/TR) BM25 + structural ranking, strict `tiktoken` budget packing, and explicit **Conflict & Uncertainty Preservation**.
6. **F. Source Verification (`aro/verifier.py`)** — Attaches canonical URL, published/modified/access dates, extraction method, and verbatim evidence quotes.
7. **G. Completeness Check (`aro/completeness.py`)** — Verifies every required query facet and automatically fetches targeted same-domain sub-pages when facets are missing.
8. **H. Cost Benchmark & Telemetry (`aro/telemetry.py`, `benchmarks/`)** — Separately tracks wire bytes, decoded bytes, HTTP requests, `304`/cache reuse, `tiktoken` payload estimates, and ground-truth LLM API usage.

---

## ⚡ Quick Start

```bash
git clone https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER.git
cd AI-RESEARCH-OPTIMIZER
uv sync

# Run optimized research on any URL
uv run aro research "https://www.renault.co.uk/hybrid-cars/clio/specifications.html" \
  --query "What are the engine options, gearbox, fuel consumption, and boot capacity?" \
  --facets "engine,transmission,fuel_consumption,trunk_volume"

# Discover a site's cheapest access paths first
uv run aro discover "https://developers.cloudflare.com/workers/platform/limits/"

# Force conditional HTTP 304 revalidation / delta check
uv run aro research "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/" \
  --query "Who are the instructors and what language is taught?" --revalidate
```

---

## 🔌 Supported AI Agent Platforms

Install as a native Agent Skill across all 3 platforms in one command (live-verified on `agy 1.5.23`, `codex-cli 0.146.0`, and `claude 2.1.334`):

```bash
# Install globally (~/.agents/skills, ~/.claude/skills, ~/.codex/skills)
python3 scripts/install.py --platforms all

# Or install into a specific project workspace
python3 scripts/install.py --platforms all --workspace /path/to/your/project

# Verify installation & adapters
python3 scripts/verify_platforms.py
```

| Platform | Skill Path | Adapter | Live Verified |
| :--- | :--- | :--- | :---: |
| **Google Antigravity** | `.agents/skills/ai-research-optimizer/` | `adapters/antigravity/skills.json` | ✅ `agy 1.5.23` |
| **OpenAI Codex** | `.codex/skills/ai-research-optimizer/` | `agents/openai.yaml` | ✅ `codex-cli 0.146.0` |
| **Anthropic Claude Code** | `.claude/skills/ai-research-optimizer/` | `adapters/claude-code/SKILL.claude.md` | ✅ `claude 2.1.334` |

---

## 🧪 Run Tests & Benchmarks Yourself

```bash
# Automated unit & integration tests (8/8)
uv run pytest -v

# 10-site comparative A/B benchmark (Normal vs Skill)
uv run python benchmarks/run_benchmark.py

# 10 advanced stress & resilience scenarios
uv run python benchmarks/run_advanced_tests.py

# Regenerate charts
uv run python benchmarks/plot_results.py
```

---

## 📄 Türkçe Özet

Bu projenin tam Türkçe dokümantasyonu için 👉 **[README.tr.md](./README.tr.md)** ve 15 bölümlük kapsamlı performans raporu için 👉 **[docs/PERFORMANCE_REPORT.md](./docs/PERFORMANCE_REPORT.md)** dosyalarına göz atabilirsiniz.

## License

[MIT](./LICENSE)
