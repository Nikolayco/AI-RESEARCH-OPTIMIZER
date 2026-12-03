# AI Research Optimizer — Architecture Reference

## Pipeline Stages (A–H)

1. **A. Smart Discovery (`aro/discovery.py`)**
   - Domain-level inspection: `robots.txt` (crawl policy, `crawl-delay`, `Sitemap:` directives), `llms.txt` index links, `sitemap.xml` / sitemap index, native `Accept: text/markdown` (`x-markdown-tokens`, `Content-Signal`), RSS/Atom `<link rel="alternate">`, JSON-LD presence, and zero-auth REST API shortcuts (Shopify `.json`, arXiv Atom API, GitHub API, WordPress `wp-json`).
   - Lazy discovery by default: single-page targets avoid 4+ extra RTTs by negotiating directly on the target URL first, triggering full sitemap/`llms.txt` discovery only on root URLs, explicit `discover` calls, failed fetches, or missing facets.

2. **B. Smart Fetch (`aro/fetcher.py`)**
   - Uses HTTP/2 with `Accept-Encoding: br, gzip, deflate` and `Accept: text/markdown, application/json;q=0.85, text/html;q=0.75, application/pdf;q=0.7`.
   - Measures actual compressed wire bytes (`response.num_bytes_downloaded`) separately from decoded bytes (`len(body)`).
   - Enforces a streaming `max_bytes` cap (default 8 MB) so giant files cannot OOM or hang the agent.
   - Automatic fallback chain: `smart_negotiate` -> `html_only_accept` (for servers returning 406/403 on `text/markdown`) -> `alternate_urls` (arXiv abstract, API endpoint, RSS).

3. **C. Intelligent Extraction (`aro/extractor.py`)**
   - Native Markdown: strips optional YAML frontmatter into metadata dates/title and splits by headings.
   - JSON APIs: specializes Shopify `/products/*.json` into compact variant/price Markdown tables + specs.
   - RSS/Atom: extracts entries with dates, titles, links, and cleaned summaries.
   - PDFs: parses page-by-page with `pypdf`, tagging each chunk with `#page=N` so only query-relevant pages consume context tokens.
   - HTML: extracts JSON-LD/Schema.org BEFORE decomposing scripts; preserves `<table>` as Markdown tables and `<dl>` key-value specs; strips noise (`nav`, `aside`, cookie banners, ads, SVGs); combines Trafilatura main-content extraction with spec-density DOM fallback; captures image alt metadata and `<track>` subtitle links without downloading media binaries.

4. **D. Smart Cache (`aro/cache.py`)**
   - SQLite database with SHA-256 content hashes, `ETag`, `Last-Modified`, `Cache-Control`, and `change_count`.
   - Adaptive TTL: news (15m), pricing/e-commerce (30m), docs (12h), PDF (24h), halved on observed mutations.
   - Conditional `If-None-Match` / `If-Modified-Since` requests exploit `HTTP 304 Not Modified` (0 body bytes).
   - Section-level diffing marks updated blocks (`UPDATED`) when hashes differ.
   - Privacy guard refuses to persist `Cache-Control: private|no-store`, requests carrying `Authorization`/`Cookie`, or sensitive URL paths (`/login`, `/account`, `/checkout`, `/billing`, `/admin`).

5. **E. Context Optimizer (`aro/optimizer.py`)**
   - Boilerplate line removal + exact SHA-256 and 4-shingle Jaccard near-duplicate deduplication.
   - Bilingual (EN/TR) query/facet synonym expansion + BM25 scoring with structural boosts for JSON-LD, tables, matching headings, and changed sections.
   - Two-pass token-budget packing: guarantees at least one top-matching section per required facet before filling remaining budget by score.
   - Explicitly surfaces **Conflict Notices** (multiple price/variant figures) and **Caveats & Uncertainties**.

6. **F. Source Verification (`aro/verifier.py`)**
   - Attaches canonical URL, published date, modified date, UTC access timestamp, extraction method, and verbatim evidence quote to every kept section.

7. **G. Completeness Check (`aro/completeness.py`)**
   - Evaluates facet coverage against the packed context.
   - When missing facets remain, ranks same-domain sub-pages from `llms.txt`, in-page links, and lazily fetched `sitemap.xml` and fetches up to `max_followups` targeted pages.

8. **H. Cost Benchmark & Telemetry (`aro/telemetry.py`, `benchmarks/`)**
   - Strictly distinguishes wire bytes, decoded bytes, `tiktoken` payload estimates (`token_source="tiktoken_estimate"`), and ground-truth LLM API usage (`token_source="api_usage"`).
