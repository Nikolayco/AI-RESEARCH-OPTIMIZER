# Changelog

All notable changes to **AI Research Optimizer (`aro`)** are documented in this file.  
This project adheres to [Semantic Versioning 2.0.0](https://semver.org/).

## [1.0.0] — 2026-12-19

### Added
- **Stable Public Python API & SemVer 2.0.0 Contract:** Formalized `aro.__all__`, added PEP 561 `aro/py.typed` marker, and published [docs/API_STABILITY.md](./docs/API_STABILITY.md).
- **GitHub Actions CI & PyPI Release Workflows:** Added [.github/workflows/ci.yml](./.github/workflows/ci.yml) (Python 3.11–3.13 matrix: `ruff`, `pytest`, `scripts/check_links.py`, `uv build`) and [.github/workflows/publish.yml](./.github/workflows/publish.yml) (Trusted Publisher OIDC for PyPI).
- **Thin Stdio MCP Wrapper (`v0.4`):** Added zero-extra-dependency JSON-RPC 2.0 MCP server in `aro/mcp_server.py` (`aro-mcp` / `aro mcp`) exposing `aro_discover`, `aro_research`, and `aro_cache_stats`.
- **4-Platform Live Agent Execution Suite (`v0.4`):** Extended `benchmarks/run_real_agent_tests.py` to test end-to-end execution across Claude Code, OpenAI Codex, Google Antigravity, and OpenCode (`benchmarks/results/v0.4/real_agent_tests.json`).
- **Versioned Benchmark Archive:** Added [benchmarks/ARCHIVE.md](./benchmarks/ARCHIVE.md) indexing all historical benchmark artifacts (`v0.1.0` through `v0.4.0`).

## [0.3.0] — 2026-12-19

### Added
- **Multi-Layer Semantic Evaluator (`aro/evaluator.py`):** Combined normalized rule scoring (`score_rule_based`), position-bias-mitigated blind pairwise LLM-as-a-Judge (`evaluate_blind_pairwise`), and blinded human rubric export/summarization (`export_human_rubric_csv`, `summarize_human_rubric_csv`).
- **Strictly Gated Headless-Browser Fallback (`aro/browser_fallback.py`):** Opt-in `--browser-fallback` (`playwright` optional extra) triggered solely on empty client-side JS shells, with a hard safety guard refusing CAPTCHA, anti-bot, and login walls.
- **Multi-Question Balanced Packing (`aro/optimizer.py`):** Added `split_subquestions()` and a per-subquestion coverage pass so every question receives dedicated evidence under tight token budgets.
- **Layout-Aware PDF Table Extraction (`aro/extractor.py`):** Added `extract_pdf_tables()` converting column-aligned PDF blocks into Markdown `table` chunks.

## [0.2.0] — 2026-12-18

### Added
- **5× Repeated Cold vs. Warm vs. HTTP 304 Validation Suite:** Mean, median, min, and max statistics across 50 live trials (`benchmarks/run_v02_validation.py`, [docs/V02_VALIDATION_REPORT.md](./docs/V02_VALIDATION_REPORT.md)).
- **Equal-Scope Parity Baseline:** Evaluates Normal Fetch with the exact same follow-up pages ARO fetches.
- **Local Resource Telemetry:** Added `cpu_time_ms` (`time.process_time()`) and `peak_memory_kb` (`tracemalloc`) to `TelemetrySummary` and CLI output.

### Fixed
- Retained short KPI stat cards whose primary metric appears in the section heading.
- Filtered corporate financial metrics (revenue, order intake, net income, billion/million-scale values) from product price-conflict detection.

## [0.1.0] — 2026-12-03

### Added
- Initial A–H web research optimization pipeline (`aro/`), `aro` CLI, open-standard `SKILL.md`, portable `scripts/aro_run.py` with `PYTHONPATH` isolation, and multi-platform installer (`Antigravity`, `Claude Code`, `Codex`, `OpenCode`, `Hermes`, `OpenClaw`).
- Initial 10-site comparative A/B benchmark, 10 advanced edge-case tests, charts, and documentation.
