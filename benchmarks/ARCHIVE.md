# Versioned Benchmark Archive

All benchmark runs are archived in raw machine-readable JSON/CSV form alongside charts and methodology notes so every release can be independently audited and compared over time.

| Version | Date (UTC) | Scope | Key Artifacts |
| :--- | :--- | :--- | :--- |
| **V0.1.0** | `2026-12-03` | 10 websites, 30 questions, 75 facts (single cold-cache pass, `Claude Haiku`) + 10 advanced edge-case tests | [`ab_benchmark_results.json`](./results/ab_benchmark_results.json), [`advanced_tests_results.json`](./results/advanced_tests_results.json), [`platform_live_verification.json`](./results/platform_live_verification.json), [`charts/`](./results/charts/) |
| **V0.2.0** | `2026-12-18` | 5× repeated trials × 10 sites (50 runs) — Cold vs. Warm Local Cache vs. HTTP 304, Equal-Scope Parity, CPU & peak memory telemetry, structured judge audit | [`v02_summary.json`](./results/v0.2/v02_summary.json), [`v02_summary.csv`](./results/v0.2/v02_summary.csv), [`v02_trials_raw.json`](./results/v0.2/v02_trials_raw.json), [`v02_trials_raw.csv`](./results/v0.2/v02_trials_raw.csv), [`human_eval_rubric.csv`](./results/v0.2/human_eval_rubric.csv), [`v0.2/charts/`](./results/v0.2/charts/), [Report](../docs/V02_VALIDATION_REPORT.md) |
| **V0.3.0** | `2026-12-19` | Position-bias-mitigated blind pairwise LLM-as-a-Judge (`seed=2026`) + blinded human rubric export | [`v03_blind_eval_summary.json`](./results/v0.3/v03_blind_eval_summary.json), [`human_eval_blind_rubric.csv`](./results/v0.3/human_eval_blind_rubric.csv), [`human_eval_blind_mapping.json`](./results/v0.3/human_eval_blind_mapping.json) |
| **V0.4.0** | `2026-12-19` | Live end-to-end agent execution tests across Antigravity, Codex, Claude Code, and OpenCode (verifying skill trigger, `aro_run.py` execution, cache side-effect, and factual fidelity) | [`real_agent_tests.json`](./results/v0.4/real_agent_tests.json) |

## Reproducing Benchmarks

```bash
# V0.1.0 comparative A/B benchmark
uv run python benchmarks/run_benchmark.py

# V0.2.0 5x repeated cold/warm/304 validation
uv run python benchmarks/run_v02_validation.py --trials 5

# V0.3.0 blind pairwise multi-layer evaluation
uv run python benchmarks/run_v03_blind_eval.py --seed 2026

# V0.4.0 live 4-platform agent execution suite
uv run python benchmarks/run_real_agent_tests.py
```
