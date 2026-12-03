# Discovery & Format Selection Heuristics

| Priority | Format / Protocol | How Detected | Typical Byte & Token Savings | Caveats |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Local Fresh Cache / HTTP 304 | SQLite TTL / `ETag` & `Last-Modified` | 100% wire bytes (local) or ~99.9% (304) | Never used for `private`/`no-store` or auth URLs |
| 2 | Native `Accept: text/markdown` | `Content-Type: text/markdown` (Cloudflare Markdown for Agents, Siemens, Pydantic, Anthropic Docs) | 80–97% vs raw HTML | Verify body length >= 80 chars; fallback to HTML if empty |
| 3 | Lightweight REST JSON API | Shopify `/products/<slug>.json`, arXiv Atom API, `<link type="application/json">` | 85–98% vs full HTML | May omit shipping/warranty pages -> Completeness Check triggers targeted HTML follow-up if needed |
| 4 | `llms.txt` Index | `/llms.txt` (non-HTML text) | Eliminates blind multi-page crawling | Static file; verify target sub-pages exist |
| 5 | Embedded JSON-LD + Clean HTML | `<script type="application/ld+json">` + Trafilatura + Markdown tables | 90–98% token reduction vs raw HTML | Client-side-only JS SPAs may hide specs in XHR bundles |
| 6 | Selective PDF Extraction | `application/pdf` / `%PDF-` header -> per-page BM25 ranking | 70–95% tokens vs full PDF dump | Scanned image-only PDFs without embedded text require OCR |
| 7 | RSS / Atom Feeds | `<link rel="alternate" type="application/rss+xml">` | 80–95% vs full news index pages | Often contains summaries only; follow article URL for deep facts |
