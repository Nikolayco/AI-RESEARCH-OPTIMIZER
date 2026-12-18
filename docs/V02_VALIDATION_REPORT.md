# AI Research Optimizer — V0.2 Independent Validation & Technical Readiness Report

> **Version:** `0.2.0`  
> **Validation Date:** `2026-12-18` (UTC)  
> **Raw Artifacts:** [`v02_summary.json`](../benchmarks/results/v0.2/v02_summary.json) · [`v02_summary.csv`](../benchmarks/results/v0.2/v02_summary.csv) · [`v02_trials_raw.json`](../benchmarks/results/v0.2/v02_trials_raw.json) · [`v02_trials_raw.csv`](../benchmarks/results/v0.2/v02_trials_raw.csv) · [`human_eval_rubric.csv`](../benchmarks/results/v0.2/human_eval_rubric.csv) · [`real_agent_tests.json`](../benchmarks/results/v0.2/real_agent_tests.json)

---

## 1. Executive Summary

V0.2 preserves the `v0.1.0` architecture and all existing public APIs while addressing four core reliability and measurement gaps identified during initial testing:

1. **5× Repeated Cold vs. Warm Cache Benchmarking:** Every site in the 10-site, 30-question corpus (`benchmarks/sites.json`) was executed 5 independent times (`50` total trials per mode), reporting **mean, median, min, and max** separately for **Cold Cache**, **Warm Local SQLite Cache**, and **Forced Conditional HTTP 304 Revalidation**.
2. **Equal-Scope Parity Baseline:** When ARO automatically fetched a follow-up page (e.g., Prusa returns/warranty policy), the Normal baseline was also given the exact same follow-up URLs (`normal_parity`) so both methods were evaluated on identical information scope.
3. **Local Resource Telemetry (CPU & Peak Memory):** Added `cpu_time_ms` (`time.process_time()`) and `peak_memory_kb` (`tracemalloc`) directly into `TelemetrySummary` and `ResearchPipeline.research()`. Hardware energy sensors (`/sys/class/powercap/intel-rapl/intel-rapl:0/energy_uj`) returned `Permission denied` for non-root users; **no estimated Watt/Joule figures are presented as measurements**.
4. **Targeted Engine Fixes:** Fixed short KPI stat card retention and eliminated corporate-financial price-conflict false positives (`Siemens` conflicts dropped to `0`), backed by 3 new regression tests (**12/12 unit tests passing**).

---

## 2. V0.1.0 vs. V0.2 Comparison

| Metric (10-Site Total) | V0.1.0 (`ab_benchmark_results.json`) | V0.2 (`v02_summary.json`, 5× mean) | Notes |
| --- | ---: | ---: | --- |
| **LLM Backend** | Claude Haiku (`claude -p`) | Codex CLI (`gpt-5.6-luna`, `reasoning=low`) | `claude` CLI hit its 5-hour account quota during the V0.2 run; Codex CLI was used and disclosed transparently. |
| **Trials per Site** | 1 (cold only) | **5** (cold, warm, 304 revalidation) | Mean, median, min, max recorded in raw JSON/CSV. |
| **Baseline Scope** | Single-page Normal | **Both** Normal Single & **Equal-Scope Parity** | Parity gives Normal the exact same Prusa follow-up page ARO fetched. |
| **Network Wire (Cold)** | `1,114.6 KB → 1,210.0 KB` (`+8.56%`) | **`1,296.6 KB → 1,214.4 KB` (`-6.34%`)** vs. Parity | Under equal scope, ARO Cold saves wire bytes even on first visit. |
| **Network Wire (Warm Local)** | Measured on 1 site (`ocw.mit.edu`) | **`1,296.6 KB → 379.7 KB` (`-70.71%`)** | 7/10 sites `0 B` wire; 3/10 (Prusa, BBC, Siemens) honor `Cache-Control: private/no-store`. |
| **Network Wire (HTTP 304)** | Measured on 1 site (`ocw.mit.edu`) | **`1,296.6 KB → 509.6 KB` (`-60.70%`)** | MIT OCW, DigitalOcean, arXiv returned `HTTP 304 Not Modified` (`0 B` body). |
| **Payload Tokens (`tiktoken`)** | `107,253 → 26,761` (`-75.05%`) | **`116,527 → 26,847` (`-76.96%`)** vs. Parity | Deterministic `cl100k_base` payload measurement. |
| **API Prompt Tokens (Total)** | `189,743 → 64,471` (`-66.02%`) | `289,474 → 200,963` (`-30.58%`) | **Important:** Codex CLI injects ~17,400 fixed harness tokens/turn (~174k across 10 turns). Excluding fixed harness overhead, marginal prompt reduction is **~76.6%**, matching `tiktoken` (`-76.96%`). |
| **Pipeline Wall Time** | Included inside total `91.84 s → 89.88 s` | Cold: **`23.79 s → 17.61 s` (`-25.96%`)**<br>Warm: **`15.69 s` (`-34.04%`)** | Local fetch + extraction + optimization time across 10 sites. |
| **Python CPU Time** | Not measured | Cold: **`20.65 s → 14.16 s` (`-31.42%`)**<br>Warm: **`13.80 s` (`-33.14%`)** | Measured via `time.process_time()`. |
| **Peak Python Memory** | Not measured | Cold: **`8,375 KB → 6,910 KB` (`-17.50%`)**<br>Warm: **`6,073 KB` (`-27.49%`)** | Mean per-site `tracemalloc` heap peak across 50 runs. |
| **Rule-Based Accuracy (75 facts)** | `69/75 (92.00%) → 73/75 (97.33%)` (`+5.33 pp`) | **`67/75 (89.33%) → 74/75 (98.67%)` (`+9.33 pp`)** | 9/10 sites at **100%**; sole miss on Siemens is live page content drift (see Section 5). |
| **Structured Judge (30 questions)** | Not run | Normal Parity: `24 correct, 6 partial, 7 errors`<br>ARO V0.2: **`28 correct, 2 partial, 0 errors`** | Blind per-method audit checking evidence, missing info, incorrect info, and source URL. |
| **Corporate Conflict False Positives** | 1 (Siemens financial metrics) | **0** | Fixed in `aro/optimizer.py` + unit-tested. |
| **Unit Tests** | 9/9 passing | **12/12 passing** | Added KPI stat card, corporate finance filter, and CPU/memory telemetry tests. |

---

## 3. 5× Repeated Trial Statistics (10-Site Aggregates)

All values below are computed from the 5 independent 10-site trial sums recorded in [`v02_trials_raw.json`](../benchmarks/results/v0.2/v02_trials_raw.json):

| Mode | Wire Bytes (mean / med / min / max) | Pipeline Wall Time ms (mean / med / min / max) | CPU Time ms (mean / med / min / max) | Peak Memory KB/run (mean / med / min / max) |
| --- | ---: | ---: | ---: | ---: |
| **Normal Single** | `1,118,258` / `1,118,276` / `1,118,186` / `1,118,366` | `21,660` / `20,732` / `19,368` / `26,595` | `19,020` / `18,246` / `16,999` / `23,203` | `6,800` / `7,403` / `1,986` / `11,680` |
| **Normal Parity** | `1,296,551` / `1,295,990` / `1,295,906` / `1,298,189` | `23,789` / `22,827` / `22,156` / `28,499` | `20,647` / `19,877` / `19,197` / `24,587` | `8,375` / `7,403` / `1,986` / `27,445` |
| **ARO Cold** | `1,214,378` / `1,214,281` / `1,214,225` / `1,214,617` | `17,613` / `17,550` / `15,400` / `20,261` | `14,160` / `14,091` / `12,528` / `15,461` | `6,910` / `5,741` / `567` / `25,801` |
| **ARO Warm Cache** | `379,699` / `379,740` / `379,476` / `379,846` | `15,691` / `16,189` / `14,036` / `16,799` | `13,805` / `14,311` / `12,191` / `14,887` | `6,073` / `5,565` / `574` / `24,181` |
| **ARO HTTP 304 Revalidate** | `509,589` / `509,436` / `507,457` / `511,794` | `17,366` / `16,964` / `16,101` / `19,848` | — | — |

![V0.2 Cold vs Warm Wire Bytes](../benchmarks/results/v0.2/charts/01_v02_cold_vs_warm_wire_bytes.png)

![V0.2 CPU, Memory, and Latency](../benchmarks/results/v0.2/charts/02_v02_cpu_memory_latency.png)

### Cache Behavior Observations
- **Deterministic Warm Context:** On all 7 cacheable sites, warm-cache runs produced **byte-for-byte identical** optimized Markdown contexts to cold-cache runs across all 5 trials (`5/5` hash match).
- **Privacy Header Compliance:** Prusa (`~300 KB`), BBC News (`~66 KB`), and Siemens (`~14 KB`) return `Cache-Control: private` / `no-store` headers; ARO intentionally refuses to cache them locally, explaining why Warm Cache wire transfer is `379.7 KB` (`-70.71%`) rather than `0 B`.
- **Conditional HTTP 304 Support:** MIT OCW, DigitalOcean, and arXiv (33-page PDF, `633.8 KB`) all returned `HTTP 304 Not Modified` with **`0 B`** body transfer on forced revalidation (`-60.70%` total wire savings).

---

## 4. Separate Resource, Cost & Energy Disclosure

| Resource Dimension | Normal Parity | ARO Cold | ARO Warm | Measurement Method |
| --- | ---: | ---: | ---: | --- |
| **Network Transfer** | `1,296.6 KB` | `1,214.4 KB` (`-6.3%`) | `379.7 KB` (`-70.7%`) | `httpx` actual wire bytes (`5×` mean) |
| **Content Payload Tokens** | `116,527` | `26,847` (`-77.0%`) | `26,847` (`-77.0%`) | `tiktoken cl100k_base` |
| **Measured API Input Tokens** | `289,474` | `200,963` (`-30.6%`) | `200,963` (`-30.6%`) | Codex CLI `turn.completed.usage` (includes ~174k fixed CLI harness tokens) |
| **List-Price API Cost** (`$1/$5 per 1M` ref) | `$0.3026` | `$0.2163` (`-28.5%`) | `$0.2163` (`-28.5%`) | Standardized list-price formula |
| **Python CPU Time** | `20.65 s` | `14.16 s` (`-31.4%`) | `13.80 s` (`-33.1%`) | `time.process_time()` (`5×` mean) |
| **Peak Python Heap Memory** | `8,375 KB` | `6,910 KB` (`-17.5%`) | `6,073 KB` (`-27.5%`) | `tracemalloc` mean per-site peak |
| **Pipeline Wall Time** | `23.79 s` | `17.61 s` (`-26.0%`) | `15.69 s` (`-34.0%`) | `time.perf_counter()` (`5×` mean) |
| **Hardware Energy (Joules)** | *Not measured* | *Not measured* | *Not measured* | `/sys/class/powercap/intel-rapl/intel-rapl:0/energy_uj` requires root; **not estimated or fabricated** |

---

## 5. Multi-Layer Accuracy Evaluation

![V0.2 Accuracy and Judge Verdicts](../benchmarks/results/v0.2/charts/03_v02_accuracy_and_judge.png)

1. **Rule-Based Scorer (75 Ground-Truth Facts):**
   - **Normal Parity:** `67 / 75` (**89.33%**) — missed Prusa stock status (`JSON-LD` absent in naive HTML strip), 5 Siemens facts (HTML fallback is a JS shell), and 2 arXiv ReAct facts (ALFWorld/WebShop truncated at the 120,000-character prompt cap).
   - **ARO V0.2 (V0.1 rules):** `73 / 75` (**97.33%**).
   - **ARO V0.2 (V0.2 normalized rules):** `74 / 75` (**98.67%**) — fixing the `**64 vCPUs**` Markdown bold formatting quirk brought DigitalOcean to `100%`.
   - **Live Content Drift Discovery (Siemens):** The single remaining rule-based miss (`co2_avoided`: expected `694` / `90%`) occurred because Siemens updated its live About Us page to **`972 Mt CO₂e`** (since FY2023) and **`56.3%`** EU taxonomy-aligned revenue. ARO V0.2 extracted the updated live figures accurately.
2. **Independent Structured Judge (30 Questions, Blind Per Method):**
   - **Normal Parity:** `24` correct, `6` partial, `0` incorrect, **`7`** incorrect/hallucinated items flagged.
   - **ARO V0.2:** **`28`** correct, **`2`** partial, **`0`** incorrect, **`0`** incorrect/hallucinated items flagged.
3. **Human Evaluation Rubric:**
   - Exported to [`human_eval_rubric.csv`](../benchmarks/results/v0.2/human_eval_rubric.csv) with all 30 questions, ground-truth checklists, and Normal vs. ARO answers alongside blank human-scoring columns (`human_score_normal_0_to_2`, `human_score_aro_0_to_2`, `human_reviewer_notes`). No human scores were fabricated.

---

## 6. Real End-to-End Agent Integration Tests

Executed via [`benchmarks/run_real_agent_tests.py`](../benchmarks/run_real_agent_tests.py) against live `https://blog.cloudflare.com/markdown-for-agents/` with unique per-agent SQLite cache paths to verify actual script invocation and factual transfer (not merely skill discovery):

| Platform | CLI | Script Executed (`aro_run.py`) | Cache Side-Effect Verified | Factual Accuracy | Elapsed | Result |
| --- | --- | :---: | :---: | :---: | ---: | :---: |
| **OpenAI Codex** | `codex exec` | Yes | Yes | `5 / 5` | `36.2 s` | **PASS** |
| **Google Antigravity** | `agy -p` | Yes | Yes | `5 / 5` | `32.4 s` | **PASS** |
| **Anthropic Claude Code** | `claude -p` | Blocked by account quota | Blocked | `0 / 5` | `5.2 s` | **QUOTA-BLOCKED** |

> **Honest Note on Claude Code:** During this validation window, `claude -p` returned `api_error` (`You've hit your 5-hour limit`). Skill discovery was verified previously in [`platform_live_verification.json`](../benchmarks/results/platform_live_verification.json), and end-to-end execution should be re-run once quota resets.

---

## 7. Honest Production Readiness Assessment

**Is AI Research Optimizer V0.2 ready for general use?**

- **Ready for daily developer and AI agent use (Beta / Early Production):**
  - Core research pipeline (`aro research`, `aro discover`, `aro cache`, `scripts/aro_run.py`) is fast, deterministic, zero-API-key, and well-tested (`12/12` unit tests, `10/10` edge-case tests, `50` repeated live trials).
  - Proven `~77%` payload token reduction, `-70.7%` warm-cache wire transfer, `-60.7%` HTTP 304 revalidation savings, `-31.4%` CPU time, and `98.67%` factual accuracy with `0` judge-flagged hallucinations.
  - Confirmed real end-to-end execution on **Google Antigravity** and **OpenAI Codex**.
- **Not yet `v1.0` general-purpose production for every website class:**
  1. **JS-only SPAs without Markdown/JSON-LD:** Sites that render exclusively via client-side JavaScript and do not support `Accept: text/markdown` or structured metadata still require an optional headless browser fallback (not bundled in `v0.2.0`).
  2. **Authenticated / anti-bot gated sites:** Sites behind Cloudflare Turnstile, CAPTCHAs, or login walls are intentionally not bypassed and return clean warnings.
  3. **Live-web benchmark drift:** Static keyword checklists decay over time (as demonstrated by Siemens updating `694 Mt` → `972 Mt`); V0.3 should combine snapshot-pinned offline regression corpora with live-web checks.
  4. **Claude Code end-to-end re-verification:** Needs a single re-run of `benchmarks/run_real_agent_tests.py` after account quota reset to complete 3/3 live agent execution sign-off.
