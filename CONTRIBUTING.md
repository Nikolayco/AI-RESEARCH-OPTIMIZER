# Contributing to AI Research Optimizer

Thank you for your interest in contributing to **AI Research Optimizer**! We value technical rigor, transparent measurements, and clean, minimal code.

---

## Ways to Contribute

- **Bug Fixes & Edge Cases:** Extraction issues on real websites, malformed sitemaps/JSON-LD, encoding quirks, or cache behavior.
- **Format & Discovery Improvements:** Better table/spec extraction, PDF parsing, subtitle handling, or structured API discovery.
- **Benchmarks & Evaluation:** New reproducible site test cases, repeated-trial statistical harnesses, or accuracy auditing rubrics.
- **Platform Adapters:** Verified integrations and runner tests for `SKILL.md`-compatible agent runtimes.
- **Documentation:** Clarifying guides, fixing broken examples, or improving multilingual docs.

---

## Development Setup

```bash
git clone https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER.git
cd AI-RESEARCH-OPTIMIZER
uv sync
```

Run the test suite and platform verifier:

```bash
uv run pytest -v
python3 scripts/verify_platforms.py
```

---

## Pull Request Guidelines

1. **Keep changes focused:** One logical feature, bug fix, or documentation improvement per PR.
2. **Preserve existing behavior:** Do not break existing CLI flags, dataclass fields, or passing tests without a clear migration note.
3. **Write tests:** Add unit or local-HTTP integration tests in [`tests/test_core.py`](./tests/test_core.py) for any bug fix or new extractor/cache rule.
4. **Be honest with benchmarks:** Never cherry-pick sites, hide regressions, or conflate `tiktoken` estimates with ground-truth LLM API usage or network wire bytes. Commit raw JSON logs when updating benchmark tables.
5. **Respect web & security boundaries:** Do not add CAPTCHA solvers, anti-bot evasion, or authentication bypass logic.
6. **Verify before opening a PR:**
   - `uv run pytest -v` passes cleanly (including under polluted `PYTHONPATH`).
   - `python3 scripts/verify_platforms.py` passes.
   - All modified README/doc commands and links are tested against the repository.

---

## Reporting Issues

Please use the repository issue templates:
- [Bug Report](./.github/ISSUE_TEMPLATE/bug_report.md)
- [Feature Request](./.github/ISSUE_TEMPLATE/feature_request.md)
- [Benchmark Report](./.github/ISSUE_TEMPLATE/benchmark_report.md)

For security vulnerabilities, please follow [SECURITY.md](./SECURITY.md) instead of opening a public issue.
