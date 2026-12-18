# Public Python API & Semantic Versioning Guarantees

Starting with **`v1.0.0`**, **AI Research Optimizer (`aro`)** follows [Semantic Versioning 2.0.0](https://semver.org/):

- **MAJOR (`X.0.0`):** Breaking changes to any symbol listed in `aro.__all__`, CLI flags, or MCP tool input schemas.
- **MINOR (`1.Y.0`):** Backward-compatible new features, extractors, optional flags, or additive dataclass/JSON fields.
- **PATCH (`1.0.Z`):** Bug fixes, parser resilience improvements, and documentation updates without API breaks.

---

## Stable Public Python API (`aro.__all__`)

All symbols exported in `aro.__all__` are covered by the `1.x` stability contract:

| Symbol | Module | Role |
| --- | --- | --- |
| `ResearchPipeline` | `aro.pipeline` | End-to-end research orchestrator (`research()`, `discover_only()`) |
| `SmartCache` | `aro.cache` | SQLite ETag/Last-Modified cache with delta diff and privacy guards |
| `ResearchReport`, `DiscoveryProfile`, `OptimizedContext`, `CompletenessReport`, `TelemetrySummary`, `TokenUsage`, `ExtractedContent`, `FetchResult`, `SectionChunk`, `EvidenceItem`, `ConflictNotice` | `aro.models` | Typed dataclasses (all support `.to_dict()` where applicable) |
| `count_tokens`, `estimate_cost_usd` | `aro.telemetry` | Deterministic `tiktoken` counting and list-price cost estimation |
| `is_empty_js_shell` | `aro.browser_fallback` | Deterministic JS-shell detector with anti-bot/CAPTCHA refusal guard |
| `score_rule_based`, `evaluate_blind_pairwise`, `export_human_rubric_csv`, `summarize_human_rubric_csv`, `RuleScore`, `BlindPairwiseResult` | `aro.evaluator` | Multi-layer rule, blind pairwise LLM-as-a-Judge, and human rubric utilities |

Type information is declared via PEP 561 (`aro/py.typed`).

---

## Stable CLI & MCP Interfaces

- **CLI entry points:** `aro` / `ai-research-optimizer` (`discover`, `research`, `cache`, `mcp`) and portable runner `scripts/aro_run.py`.
- **MCP stdio server:** `aro-mcp` (or `aro mcp`) exposing JSON-RPC 2.0 tools `aro_discover`, `aro_research`, and `aro_cache_stats`.
- Existing JSON output fields are preserved across `1.x`; new fields are additive only.
