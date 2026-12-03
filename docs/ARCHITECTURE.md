# Architecture Guide

This document describes the internal architecture, data models, and execution flow of **AI Research Optimizer (`aro`)** (`v0.1.0`).

---

## System Overview

AI Research Optimizer runs as a local Python pipeline invoked either directly through the `aro` CLI, programmatically via `ResearchPipeline`, or by AI agents through the portable skill runner [`scripts/aro_run.py`](../scripts/aro_run.py).

```mermaid
flowchart TD
    Caller["CLI / Python API / Agent Skill"] --> Pipeline["ResearchPipeline (aro/pipeline.py)"]
    Pipeline --> A["A. SmartDiscoverer (aro/discovery.py)"]
    Pipeline --> B["B. SmartFetcher (aro/fetcher.py)"]
    B <--> D["D. SmartCache (aro/cache.py)"]
    Pipeline --> C["C. IntelligentExtractor (aro/extractor.py)"]
    Pipeline --> E["E. ContextOptimizer (aro/optimizer.py)"]
    E --> F["F. Source Verification (aro/verifier.py)"]
    Pipeline --> G["G. Completeness Check (aro/completeness.py)"]
    G -- "Targeted same-domain follow-up" --> B
    Pipeline --> H["H. TelemetryTracker (aro/telemetry.py)"]
```

---

## Component Breakdown (A–H)

### A. Smart Discovery (`aro/discovery.py`)
- **Zero-waste adaptive mode (default for deep URLs):** Avoids paying 3–4 extra HTTP round-trips upfront. Inspects URL structure for known zero-auth REST shortcuts (e.g., Shopify `/products/<handle>.json`, arXiv Atom API, GitHub repo API) and inspects inline HTML signals (`application/ld+json`, `<link rel="alternate">`) on the fetched response.
- **Full domain discovery (`aro discover` or `--full-discovery` / root URLs):** Probes `robots.txt` (crawl permission, `crawl-delay`, `Sitemap:` entries), `/llms.txt` (Markdown link index), lightweight `HEAD` negotiation probe for `Accept: text/markdown`, and `sitemap.xml`.
- **Enterprise Sitemap Protection:** Sitemap fetches are gated by a `HEAD` size check (`> 512 KB` skipped) and a hard `256 KB` (`262,144 B`) streaming byte cap so multi-megabyte sitemaps cannot stall research.

### B. Smart Fetch (`aro/fetcher.py`)
- Uses `httpx.Client(http2=True, follow_redirects=True)` with `Accept-Encoding: br, gzip, deflate`.
- Sends `Accept: text/markdown, text/x-markdown;q=0.95, application/json;q=0.85, application/xml;q=0.8, text/html;q=0.75, application/pdf;q=0.7, */*;q=0.5`.
- Measures **wire bytes** (`response.num_bytes_downloaded`, compressed) separately from **decoded bytes** (`len(body)`).
- Streams responses with a `max_bytes` safety cap (default `8 MB`).
- **Fallback chain (`fetch_with_fallback`):**
  1. Smart content negotiation (`text/markdown` / JSON / HTML / PDF).
  2. If status is `0`, `403`, `406`, or `415` — or if a negotiated Markdown response is shorter than 80 characters — retries with standard `Accept: text/html,application/xhtml+xml,*/*`.
  3. If still failing, tries discovered lightweight alternate URLs (e.g., `arxiv.org/abs/<id>` for blocked PDF URLs).

### C. Intelligent Extraction (`aro/extractor.py`)
Routes by detected content format (`markdown_negotiated`, `llms_txt`, `json_api`, `rss`, `pdf`, `html`):
- **Markdown:** Parses YAML frontmatter (`title`, `description`, `date`, `updated`) and splits by headings (`H1`–`H4`), chunking sections longer than 2,500 chars for granular pruning.
- **JSON API:** Specializes Shopify `/products/*.json` into compact variant/price Markdown tables; formats generic JSON cleanly.
- **RSS / Atom:** Parses `<item>` / `<entry>` titles, links, dates, and cleaned HTML summaries.
- **PDF:** Extracts page-by-page using `pypdf`, tagging each chunk with `<url>#page=N` so downstream ranking drops irrelevant pages.
- **HTML:**
  1. Extracts `<script type="application/ld+json">` **before** stripping scripts and distills high-value Schema.org entities (`Product`, `Offer`, `Car`, `Vehicle`, `Article`, `NewsArticle`, `Organization`, `Course`, `FAQPage`, `VideoObject`, etc.).
  2. Extracts `<track kind="subtitles|captions">`, image `alt`/`src` metadata (no binary downloads), and up to 120 same-page links (for Completeness Check).
  3. Removes noise tags (`script`, `style`, `svg`, `iframe`, `form`, cookie/ad banners) while preserving elements matching `PRESERVE_CLASS_RE` (`course-info`, `product-info`, `spec`, `pricing`, `metadata`, `fact`).
  4. Converts HTML `<table>` elements to Markdown tables and `<dl>` lists to key-value specifications.
  5. Combines `trafilatura.extract(..., output_format="markdown", include_tables=True)` with cleaned DOM section fallback when technical spec density is higher in the raw DOM.

### D. Smart Cache (`aro/cache.py`)
- SQLite table `http_cache` storing `url`, `final_url`, `content_type`, `format_used`, `body`, `text`, `content_hash` (SHA-256), `etag`, `last_modified`, `cache_control`, `fetched_at`, `ttl_seconds`, and `change_count`.
- **Fresh Hit:** Returns cached entry immediately (`0` HTTP requests, `0` wire bytes).
- **Conditional Revalidation (`HTTP 304`):** Sends `If-None-Match` / `If-Modified-Since`; refreshes `fetched_at` on `304 Not Modified` with `0` body bytes transferred.
- **Delta Diffing:** When SHA-256 changes, compares paragraph blocks via `difflib.SequenceMatcher`, records a change summary warning, and tags modified sections (`is_changed=True`).
- **Adaptive TTL:** Respects `Cache-Control: max-age` (clamped between 60 s and 7 days) or assigns category defaults (`news`: 15 min, `pricing`/`ecommerce`: 30 min, `default`: 1 hr, `docs`: 12 hr, `pdf`: 24 hr), decaying TTL as `change_count` increases.
- **Privacy Guard (`is_cacheable`):** Blocks caching when `Cache-Control` contains `private` or `no-store`, when `Authorization`/`Cookie` headers are sent, or when the URL matches sensitive patterns (`login`, `auth`, `account`, `checkout`, `billing`, `admin`, `invoice`, etc.).

### E. Context Optimizer (`aro/optimizer.py`)
1. Strips boilerplate lines and deduplicates exact (SHA-256) and near-duplicate (4-shingle Jaccard ≥ 0.78) blocks.
2. Expands query and facet terms across bilingual (EN/TR) domain synonym groups (`engine/motor`, `transmission/şanzıman`, `fuel/yakıt`, `trunk/bagaj`, `price/fiyat`, `warranty/garanti`, etc.).
3. Scores candidate chunks using BM25 + structural boosts (`+3.5` structured data, `+2.5` tables, `+6.0` PDF Page 1 abstract anchor, `+2.5` heading match, `+2.0` changed sections, `+0.6` numeric density).
4. Packs sections within `max_tokens` (`tiktoken cl100k_base`) in two passes: first guaranteeing at least one matching section per required facet, then filling remaining budget by score, and restoring original document order.
5. Detects multi-value pricing conflicts (`ConflictNotice`) and caveat/uncertainty lines (`may vary`, `subject to change`, `starting from`).

### F. Source Verification (`aro/verifier.py`)
Selects the highest-signal verbatim line per kept section and emits structured `EvidenceItem` records (`claim_topic`, `source_url`, `content_date`, `modified_date`, `accessed_at`, `extraction_method`, `quote`).

### G. Completeness Check (`aro/completeness.py`)
- Infers required facets from `--facets` or query keywords.
- Evaluates facet coverage strictly against **extracted evidence content only** (excluding the echoed query header).
- When missing facets remain and `max_followups > 0`, ranks same-domain non-binary links (excluding `.pdf`, images, and `assets.`/`cdn.` subdomains) from `llms.txt`, in-page links, and lazily inspected `sitemap.xml`, requiring ≥ 2 missing-facet term matches or an explicit spec/pricing/warranty/contact path.

### H. Telemetry (`aro/telemetry.py`)
Tracks every `HttpEvent`, byte counts, cache reuse, timing breakdowns, and `TokenUsage`, explicitly labeling `token_source` as `"tiktoken_estimate"` unless ground-truth `"api_usage"` is attached.

---

## Core Data Models (`aro/models.py`)

| Dataclass | Purpose |
| :--- | :--- |
| `DiscoveryProfile` | Site discovery metadata (`robots_allowed`, `llms_txt_url`, `supports_markdown_negotiation`, `api_endpoints`, `preferred_strategy`) |
| `FetchResult` | Raw & decoded response, wire/decoded bytes, `ETag`/`Last-Modified`, `304`/cache flags, diff summary, fallback chain |
| `ExtractedContent` | Title, dates, `SectionChunk` list, Markdown tables, JSON-LD items, prices, specs, links, image metadata, captions |
| `OptimizedContext` | Final Markdown payload, token counts & reduction %, conflicts, uncertainties, `EvidenceItem` list |
| `CompletenessReport` | Facet statuses, `coverage_ratio`, `missing_facets`, `followup_urls_tried`, `is_complete` |
| `TelemetrySummary` | Aggregate bytes, HTTP/cache counters, latency breakdown, `TokenUsage`, event log |
| `ResearchReport` | Top-level serializable return object from `ResearchPipeline.research()` |
