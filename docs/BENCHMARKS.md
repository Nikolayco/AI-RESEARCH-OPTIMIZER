# Benchmarks & Empirical Evaluation

This document presents the initial `v0.1.0` benchmark methodology, raw dataset metrics, per-site breakdowns, and advanced stress test results.

> **V0.2 Repeated Validation Available:** For the **5× repeated cold/warm/304 validation**, equal-scope parity baseline, CPU/memory telemetry, multi-layer structured judge evaluation, and live end-to-end agent execution tests, see **[`docs/V02_VALIDATION_REPORT.md`](./V02_VALIDATION_REPORT.md)** and raw artifacts in [`benchmarks/results/v0.2/`](../benchmarks/results/v0.2/).

All V0.1.0 numbers on this page are taken directly from committed raw JSON artifacts:
- [`benchmarks/results/ab_benchmark_results.json`](../benchmarks/results/ab_benchmark_results.json) (Round 3 — current shipping behavior)
- [`benchmarks/results/ab_benchmark_results_round1.json`](../benchmarks/results/ab_benchmark_results_round1.json) & [`ab_benchmark_results_round2.json`](../benchmarks/results/ab_benchmark_results_round2.json) (earlier iterations preserved for transparency)
- [`benchmarks/results/advanced_tests_results.json`](../benchmarks/results/advanced_tests_results.json) (10 edge-case scenarios)
- [`benchmarks/results/platform_live_verification.json`](../benchmarks/results/platform_live_verification.json) (tri-platform live discovery check)

For the Turkish-language 15-section evaluation report, see [`docs/PERFORMANCE_REPORT.md`](./PERFORMANCE_REPORT.md).

---

## 1. Test Environment & Methodology

| Parameter | Value |
| :--- | :--- |
| **Date Executed** | 2026-12-03 (live outbound HTTPS) |
| **Host Environment** | Linux (`x86_64`), Python 3.13.5, `uv` virtualenv |
| **LLM Model** | `Claude Haiku` (`claude --model haiku --output-format json`) |
| **LLM Runner Parity** | Identical `--system-prompt`, `--mcp-config '{"mcpServers":{}}'`, `--tools ""`, `--max-turns 1`, `--no-session-persistence` for both Test A and Test B |
| **Websites Tested** | 10 public websites across 10 sectors ([`benchmarks/sites.json`](../benchmarks/sites.json)) |
| **Questions & Ground Truth** | 30 fixed questions (3 per site), 75 verifiable ground-truth facts verified directly from live pages prior to scoring |
| **Cache Parity** | Equal cold-cache condition per site (Test A has no cache; Test B uses a fresh empty SQLite DB per site) |
| **Test A (Normal Fetch)** | Standard `Accept: text/html` GET, strips `<script>`/`<style>`/`<svg>`, converts full `<body>` via `markdownify` (or extracts all PDF pages), capped at 120,000 characters |
| **Test B (AI Research Optimizer)** | `ResearchPipeline(max_tokens=2600, max_followups=1)` |

### Important Metric Separation

- **Measured API Prompt Tokens** (`api_prompt_tokens`): Ground-truth total input tokens (`input_tokens + cache_creation_input_tokens + cache_read_input_tokens`) returned by Claude's API usage object. Includes fixed CLI system prompt overhead (~3.5K–4.5K tokens).
- **Estimated Content Payload Tokens** (`payload_tokens_tiktoken`): Deterministic `tiktoken` (`cl100k_base`) count of the exact user prompt payload (questions + fetched content), isolating research content size from CLI system prompt overhead.
- **Network Wire Bytes vs. Decoded Bytes**: Compressed bytes transferred on the wire (`httpx` `num_bytes_downloaded`) vs. uncompressed body bytes (`len(content)`). **Network bandwidth savings are separate from LLM token savings**: on HTML-only origins without `Accept: text/markdown` or a JSON API, cold-cache wire bytes are identical (`0%` reduction), whereas token counts drop sharply via local extraction and pruning.

---

## 2. Aggregate Cold-Cache Results (10 Sites, 30 Questions, 75 Facts)

| Metric | Measurement Source | Normal Fetch (Test A) | AI Research Optimizer (Test B) | Delta |
| :--- | :--- | ---: | ---: | :---: |
| **Measured API Prompt Tokens** | Real `Claude Haiku` API | 189,743 | **64,471** | **-66.02%** |
| **Measured API Completion Tokens** | Real `Claude Haiku` API | 11,981 | **10,961** | **-8.51%** |
| **Estimated Content Payload Tokens** | `tiktoken` (`cl100k_base`) | 107,253 | **26,761** | **-75.05%** |
| **List-Price API Cost (`$1/$5` / 1M)** | Computed from real API tokens | $0.249648 | **$0.119276** | **-52.22%** |
| **Raw Session `api_cost_usd`** | CLI billing (includes prompt-cache R/W) | $0.013663 | $0.018373 | +34.47%* |
| **Network Wire Bytes (Cold)** | Compressed HTTP wire | 1,114,619 B | 1,209,999 B | +8.56%† |
| **Network Decoded Bytes (Cold)** | Uncompressed HTTP body | 3,959,465 B | 4,576,785 B | +15.59%† |
| **HTTP Requests** | Count | 10 | 18 | +8 |
| **Total Research Duration (Cold)** | Network + processing + LLM | 91.84 s | **89.88 s** | **-2.13%** |
| **Factual Accuracy (75 facts)** | Normalized rule rubric | 69/75 (92.00%) | **73/75 (97.33%)** | **+5.33 pp** |
| **Source URL Citation Accuracy** | Exact target URL check | 100.0% | 100.0% | 0.0 pp |

*\*Why raw session `api_cost_usd` differed from list-price cost:* Across sequential runs in the same hour, Test A's repeated prompt prefixes hit Claude's prompt-cache read discount while fresh Test B context payloads incurred prompt-cache write charges. Uncached list-price cost computed from real API tokens (`$0.2496 → $0.1193`, `-52.22%`) is the apples-to-apples comparison.  
*†Why cold wire bytes were +8.56% overall:* On Prusa MK4S, Completeness Check fetched 1 additional return-policy page (`+175,961 B` wire) to cover the `warranty_shipping` facet. Excluding that single follow-up, cold wire bytes across the remaining 9 sites decreased by `-8.1%`.

---

## 3. Per-Site Breakdown (Cold Cache)

| # | Sector & Site | Format Used (Test B) | Wire Bytes (A → B) | Payload Tokens `tiktoken` (A → B) | Measured API Prompt Tokens (A → B) | Duration ms (A → B) | Accuracy (A → B) |
| :-: | :--- | :--- | ---: | ---: | ---: | ---: | :---: |
| 1 | **Automotive** — Renault UK Clio | `html` | 61.9K → 61.9K (0.0%) | 5,012 → 2,422 (-51.7%) | 9,788 → 5,979 (-38.9%) | 7,947 → 7,599 (-4.4%) | 10/10 → 10/10 |
| 2 | **E-commerce** — Prusa MK4S | `html` (+1 followup) | 121.9K → 297.8K (+144.4%) | 12,281 → 3,259 (-73.5%) | 21,183 → 7,348 (-65.3%) | 10,711 → 10,925 (+2.0%) | 8/8 → 8/8 |
| 3 | **Tech** — Cloudflare Blog | `markdown_negotiated` | 54.5K → **6.2K (-88.7%)** | 13,126 → 3,200 (-75.6%) | 24,473 → 7,374 (-69.9%) | 7,856 → 7,550 (-3.9%) | 7/7 → 7/7 |
| 4 | **News** — BBC Technology | `html` | 63.7K → 64.5K (+1.4%) | 4,524 → 1,705 (-62.3%) | 9,208 → 4,902 (-46.8%) | 8,835 → 7,725 (-12.6%) | 6/6 → 6/6 |
| 5 | **Corporate** — Siemens About | `markdown_negotiated` | 16.2K → **14.4K (-11.4%)** | 1,715 → 3,275 (+91.0%)* | 4,947 → 7,335 (+48.3%)* | 9,130 → 10,237 (+12.1%) | **2/7 (28.6%) → 6/7 (85.7%)** |
| 6 | **Catalog** — Apple MacBook Air | `html` | 52.2K → 52.2K (0.0%) | 8,262 → 2,891 (-65.0%) | 15,539 → 6,920 (-55.5%) | 12,079 → 12,629 (+4.5%) | 8/8 → 8/8 |
| 7 | **Docs** — Cloudflare Workers | `markdown_negotiated` | 40.3K → **9.0K (-77.6%)** | 14,801 → 3,046 (-79.4%) | 27,200 → 7,219 (-73.5%) | 8,111 → 7,866 (-3.0%) | 8/8 → 8/8 |
| 8 | **Education** — MIT OCW 6.0001 | `html` | 10.2K → 10.2K (0.0%) | 3,429 → 1,065 (-68.9%) | 7,576 → 3,841 (-49.3%) | 6,243 → 6,849 (+9.7%) | 8/8 → 8/8 |
| 9 | **Cloud** — DigitalOcean Droplets | `html` | 60.0K → 60.0K (0.0%) | 10,356 → 3,220 (-68.9%) | 18,755 → 7,301 (-61.1%) | 8,880 → 8,397 (-5.4%) | 5/6 → 5/6† |
| 10 | **PDF** — arXiv ReAct (33 pages) | `pdf` | 633.8K → 633.8K (0.0%) | 33,747 → **2,678 (-92.1%)** | 51,074 → **6,252 (-87.8%)** | 12,047 → **10,104 (-16.1%)** | 7/7 → 7/7 |

*\*On Siemens, Test A received a largely empty client-side JS HTML shell (only 1,715 tokens and 28.6% accuracy), whereas Test B negotiated `Accept: text/markdown` and retrieved the real corporate content (85.7% accuracy, +57.1 pp).*  
*†Post-run manual inspection of `ab_benchmark_results.json` showed both Test A and Test B actually answered `"up to 64 vCPUs and 512 GB RAM"` accurately on DigitalOcean; the rule-based scorer missed `64 vCPUs` due to Markdown bold formatting (`**64 vCPUs**`) and plural `s`. This is documented as a known limitation of rule-only scoring.*

---

## 4. Benchmark Charts

![Token Consumption Comparison](../benchmarks/results/charts/01_token_comparison.png)
![Network Transfer and Cache 304 Impact](../benchmarks/results/charts/02_bytes_and_cache.png)
![Factual Accuracy and End-to-End Latency](../benchmarks/results/charts/03_accuracy_and_latency.png)
![Overall Cold-Cache Summary](../benchmarks/results/charts/04_overall_savings_summary.png)

---

## 5. Advanced Stress & Resilience Tests (10/10 Passed)

From [`benchmarks/results/advanced_tests_results.json`](../benchmarks/results/advanced_tests_results.json):

| # | Scenario | Target | Result | Measured Output |
| :-: | :--- | :--- | :---: | :--- |
| 1 | Repeat visit (Local Cache + Live `HTTP 304`) | `ocw.mit.edu` (6.0001) | Pass | Cold: `10,218 B` (`517.7 ms`); Warm local: **`0 B`** (`133.3 ms`); Revalidate `304`: **`0 B`** body (`195.4 ms`) |
| 2 | Changed page delta detection | Local HTTP server (`$29 → $39`) | Pass | SHA-256 mutation + section diff detected; `$39` extracted |
| 3 | Very large HTML page (1.18 MB) | `rfc-editor.org/rfc/rfc9110.html` | Pass | `376,166 → 2,357` tokens (`-99.37%`), `3.81 s` |
| 4 | Image-heavy page | `commons.wikimedia.org/wiki/Main_Page` | Pass | `1` HTTP request, `0` binary image downloads, `-98.23%` tokens (`837 ms`) |
| 5 | Large 33-page PDF (633 KB) | `arxiv.org/pdf/2210.03629` | Pass | `33,604 → 1,796` tokens (`-94.66%`), kept 2 of 32 pages |
| 6 | Table-heavy documentation | `developers.cloudflare.com/workers/platform/limits/` | Pass | Native Markdown (`9,018 B`), Markdown tables preserved (`276 ms`) |
| 7 | Corrupted / missing sitemap | Local server with malformed XML | Pass | Graceful recovery via in-page link to `/warranty-info` (`100%` completeness) |
| 8 | Site without Markdown support | `renault.co.uk` Clio specs | Pass | Clean HTML + `<dl>` fallback (`140,314 → 2,240` raw HTML tokens, `-98.4%`) |
| 9 | Access blocks (`403` / `429`) | `frame.work` (`403`), `store.arduino.cc` (`429`) | Pass | Fallback chain attempted; blocks reported honestly with zero CAPTCHA bypass |
| 10 | Slow server & hard timeout | Local server (`1.5 s` delay vs `4.5 s` timeout at `2.5 s` cap) | Pass | Moderate lag succeeded (`1.53 s`); hard timeout cleanly aborted with warning |

---

## 6. Iterative Bug Fixes Discovered During Benchmarking

Preserving earlier benchmark rounds (`round1`, `round2`) documents real defects uncovered by live testing:
1. **Round 1 (`ab_benchmark_results_round1.json`):** Completeness follow-up followed a 3.57 MB PDF brochure on `assets.new.siemens.com`. Fixed by excluding `.pdf` and `assets.`/`cdn.` hosts from automatic speculative follow-ups.
2. **Round 1 (`advanced_tests_results_round1.json`):** Scenario 5 (`adv_05_large_pdf`) failed when inner pages outranked Page 1 (Abstract). Fixed by adding a `+6.0` structural anchor for PDF Page 1.
3. **Round 2 (`ab_benchmark_results_round2.json`):** Lazy sitemap lookup downloaded Siemens' 8.54 MB enterprise `sitemap.xml` (`35.4 s`). Fixed by adding a `HEAD` size check (`> 512 KB` skip) and a `256 KB` streaming cap on sitemap reads.

---

## 7. Known Methodological Caveats & Gaps

1. **Single Pass per Site:** The 10-site A/B run was executed once per site in Round 3; repeated 5× trials (mean/median/min/max) are not yet recorded and are scheduled for V0.2.
2. **Unequal Sub-Page Scope on Prusa:** Test B followed 1 extra sub-page (`refunds-returns_2286`) while Test A fetched only the product page.
3. **Rule-Based Scorer Only:** Automated pattern matching catches missing values deterministically but can suffer formatting false negatives (as seen on DigitalOcean's `**64 vCPUs**`) and does not substitute for blind LLM-judge or human auditing.
4. **No CPU / Memory / Hardware Energy Profiling Yet:** Current benchmark JSON tracks bytes, tokens, cost, and wall-clock latency; CPU time and peak RAM profiling are planned for V0.2.

---

## 8. Reproducing the Benchmarks

```bash
# Run the 10-site A/B benchmark (requires Claude CLI logged in for real Haiku API usage)
uv run python benchmarks/run_benchmark.py

# Run the 10 advanced edge-case scenarios (no LLM required)
uv run python benchmarks/run_advanced_tests.py

# Regenerate all 4 PNG charts from JSON results
uv run python benchmarks/plot_results.py
```
