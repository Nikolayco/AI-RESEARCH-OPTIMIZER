"""Automated unit & integration tests for AI Research Optimizer (Components A-H)."""

from __future__ import annotations

import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from aro.browser_fallback import is_empty_js_shell
from aro.cache import SmartCache, infer_ttl, is_cacheable
from aro.discovery import detect_rest_api_candidates, parse_llms_txt, parse_sitemap_urls
from aro.evaluator import (
    evaluate_blind_pairwise,
    export_human_rubric_csv,
    score_rule_based,
    summarize_human_rubric_csv,
)
from aro.extractor import extract_pdf_tables, parse_vtt_or_srt
from aro.models import ExtractedContent, FetchResult, SectionChunk
from aro.optimizer import ContextOptimizer, detect_conflicts, split_subquestions
from aro.pipeline import ResearchPipeline
from aro.telemetry import TelemetryTracker


class _MockServerState:
    version = 1
    etag = '"v1"'
    allow_markdown = True
    requests_log: list[dict] = []


class _MockHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return

    def do_HEAD(self):
        self.do_GET(send_body=False)

    def do_GET(self, send_body: bool = True):
        state = _MockServerState
        accept = self.headers.get("Accept", "")
        inm = self.headers.get("If-None-Match", "")
        state.requests_log.append({"path": self.path, "accept": accept, "if_none_match": inm})

        if self.path == "/robots.txt":
            body = b"User-agent: *\nAllow: /\nSitemap: http://127.0.0.1/sitemap.xml\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            if send_body:
                self.wfile.write(body)
            return

        if self.path == "/llms.txt":
            body = b"# Demo Site\n- [Specs](/specs.html): Technical specifications and boot volume\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown")
            self.end_headers()
            if send_body:
                self.wfile.write(body)
            return

        if self.path == "/sitemap.xml":
            # Intentionally malformed trailing tag to test resilient parser
            body = b"<urlset><url><loc>http://127.0.0.1/specs.html</loc></url></urlset>"
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.end_headers()
            if send_body:
                self.wfile.write(body)
            return

        if self.path == "/markdown-page":
            if inm == state.etag:
                self.send_response(304)
                self.send_header("ETag", state.etag)
                self.end_headers()
                return
            if "text/markdown" in accept and state.allow_markdown:
                if state.version == 1:
                    md = (
                        "---\ntitle: Demo Car\ndate: 2026-01-15\n---\n"
                        "# Demo Car\n\n## Engine\n1.6L E-Tech Full Hybrid 145 hp engine.\n\n"
                        "## Price\nStarting price is $24,900.\n"
                    )
                else:
                    md = (
                        "---\ntitle: Demo Car\ndate: 2026-06-01\n---\n"
                        "# Demo Car\n\n## Engine\n1.6L E-Tech Full Hybrid 160 hp updated engine.\n\n"
                        "## Price\nStarting price is $25,500.\n"
                    )
                body = md.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("ETag", state.etag)
                self.send_header("x-markdown-tokens", "45")
                self.end_headers()
                if send_body:
                    self.wfile.write(body)
                return

        if self.path == "/overview.html":
            html = """<!doctype html><html><head><title>Car Overview</title>
            <meta property="article:published_time" content="2026-02-10"/>
            <script type="application/ld+json">
            {"@context":"https://schema.org","@type":"Product","name":"TestCar X",
             "offers":{"@type":"Offer","price":"22000","priceCurrency":"USD"}}
            </script></head><body>
            <nav>Cookie settings Privacy Policy Menu 1 Menu 2</nav>
            <main><h1>TestCar X</h1>
            <p>Engine: 1.0 TCe 90 hp petrol engine with 6-speed manual transmission.</p>
            <p>Note: prices may vary by region.</p>
            <a href="/specs.html">Full Technical Specifications & Boot Volume</a>
            </main><footer>Copyright 2026</footer></body></html>""".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("ETag", '"ov-1"')
            self.end_headers()
            if send_body:
                self.wfile.write(html)
            return

        if self.path == "/specs.html":
            html = """<!doctype html><html><head><title>TestCar X Specs</title></head><body>
            <main><h1>Technical Specifications</h1>
            <table><tr><th>Metric</th><th>Value</th></tr>
            <tr><td>Fuel consumption (WLTP)</td><td>4.2 l/100 km</td></tr>
            <tr><td>Boot capacity</td><td>391 litres</td></tr>
            <tr><td>Trim B Price</td><td>USD 26,500</td></tr>
            </table>
            <video><track kind="captions" srclang="en" src="/captions.vtt"/></video>
            </main></body></html>""".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if send_body:
                self.wfile.write(html)
            return

        if self.path == "/js-shell":
            html = (
                b'<!doctype html><html><head><title>SPA App</title></head><body>'
                b'<div id="root"></div><noscript>You need to enable JavaScript to run this app.</noscript>'
                b'<script src="/bundle.js"></script></body></html>'
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if send_body:
                self.wfile.write(html)
            return

        if self.path == "/blocked":
            self.send_response(403)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            if send_body:
                self.wfile.write(b"Access Denied")
            return

        self.send_response(404)
        self.end_headers()


@pytest.fixture(scope="module")
def local_server():
    server = HTTPServer(("127.0.0.1", 0), _MockHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_cache_privacy_guards_and_ttl(tmp_path: Path):
    ok, _ = is_cacheable("https://example.com/account/billing")
    assert not ok
    ok2, _ = is_cacheable("https://example.com/public", cache_control="private, max-age=60")
    assert not ok2
    ok3, _ = is_cacheable("https://example.com/public", request_headers={"Authorization": "Bearer secret"})
    assert not ok3
    ok4, _ = is_cacheable("https://example.com/docs/api")
    assert ok4

    ttl_news = infer_ttl("https://bbc.com/news/tech", "text/html")
    ttl_docs = infer_ttl("https://docs.python.org/3/", "text/html")
    assert ttl_news < ttl_docs
    assert infer_ttl("https://docs.python.org/3/", "text/html", change_count=3) < ttl_docs


def test_cache_delta_diff(tmp_path: Path):
    cache = SmartCache(db_path=tmp_path / "c.sqlite3")
    url = "https://example.com/page"
    stored, changed, diff, _ = cache.put(url, url, "text/markdown", "markdown", b"A\n\nB", "A\n\nB", etag='"1"')
    assert stored and not changed and diff is None

    stored2, changed2, diff2, ch_secs = cache.put(
        url, url, "text/markdown", "markdown", b"A\n\nB updated", "A\n\nB updated", etag='"2"'
    )
    assert stored2 and changed2
    assert diff2 and "added/modified" in diff2
    assert ch_secs == ["B updated"]


def test_discovery_parsers():
    links = parse_llms_txt("- [Workers Limits](/workers/limits): CPU and memory limits", "https://developers.cloudflare.com")
    assert len(links) == 1
    assert links[0]["url"] == "https://developers.cloudflare.com/workers/limits"

    urls, children = parse_sitemap_urls("<urlset><url><loc>https://a.com/1</loc></url><sitemap><loc>https://a.com/sm2.xml</loc></sitemap></urlset>")
    assert urls == ["https://a.com/1"]
    assert children == ["https://a.com/sm2.xml"]

    apis = detect_rest_api_candidates("https://us.store.bambulab.com/products/a1-mini")
    assert "https://us.store.bambulab.com/products/a1-mini.json" in apis


def test_extractor_vtt_and_tables():
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello <b>world</b>\n\n00:00:03.000 --> 00:00:05.000\nSpecs are 145 hp\n"
    assert parse_vtt_or_srt(vtt) == "Hello world Specs are 145 hp"


def test_pipeline_markdown_304_and_changed_page(local_server: str, tmp_path: Path):
    _MockServerState.version = 1
    _MockServerState.etag = '"v1"'
    cache_file = tmp_path / "test_cache.sqlite3"

    pipe = ResearchPipeline(cache_path=cache_file, use_cache=True)
    url = f"{local_server}/markdown-page"

    # Run 1: Cold fetch (native text/markdown)
    r1 = pipe.research(url, "What is the engine and price?", required_facets=["engine", "price"])
    assert r1.discovery.supports_markdown_negotiation
    assert r1.pages_processed[0]["format_used"] == "markdown_negotiated"
    assert "145 hp" in r1.optimized_context.markdown
    assert r1.completeness.is_complete

    # Run 2: Force conditional HTTP 304 revalidation -> 0 body bytes!
    r2 = pipe.research(url, "What is the engine and price?", required_facets=["engine", "price"], force_revalidate=True)
    assert r2.telemetry.http_304_hits == 1
    assert r2.pages_processed[0]["not_modified_304"] is True
    assert r2.telemetry.cache_bytes_reused > 0

    # Run 3: Page mutates on server -> delta detected & updated section flagged!
    _MockServerState.version = 2
    _MockServerState.etag = '"v2"'
    r3 = pipe.research(url, "What is the engine and price?", required_facets=["engine", "price"], force_revalidate=True)
    assert r3.pages_processed[0]["changed_from_cache"] is True
    assert "160 hp" in r3.optimized_context.markdown
    assert any("Content changed" in w for w in r3.warnings)


def test_pipeline_completeness_followup_and_conflicts(local_server: str, tmp_path: Path):
    pipe = ResearchPipeline(cache_path=tmp_path / "f.sqlite3", use_cache=False, max_followups=2)
    r = pipe.research(
        f"{local_server}/overview.html",
        "What are the engine, transmission, fuel consumption, boot capacity, and price?",
        required_facets=["engine", "transmission", "fuel_consumption", "trunk_volume", "price"],
    )
    # Must automatically follow /specs.html to obtain fuel_consumption and trunk_volume!
    assert any("/specs.html" in u for u in r.completeness.followup_urls_tried)
    assert r.completeness.is_complete
    assert "391 litres" in r.optimized_context.markdown
    assert "4.2 l/100 km" in r.optimized_context.markdown
    # Must preserve conflicts ($22000 vs USD 26,500) & uncertainty ("may vary")
    assert len(r.optimized_context.conflicts) >= 1
    assert len(r.optimized_context.uncertainties) >= 1
    # Must preserve source verification evidence
    assert len(r.optimized_context.evidence) >= 1
    assert r.optimized_context.evidence[0].source_url.startswith("http://127.0.0.1")


def test_pipeline_handles_403_gracefully(local_server: str, tmp_path: Path):
    pipe = ResearchPipeline(cache_path=tmp_path / "b.sqlite3", use_cache=False)
    r = pipe.research(f"{local_server}/blocked", "What is on this page?")
    assert any("403" in w for w in r.warnings)


def test_telemetry_distinguishes_api_vs_estimate():
    t = TelemetryTracker(model="claude-haiku-4-5")
    t.set_payload_tokens(10000, 1200)
    assert t.summary.token_usage.token_source == "tiktoken_estimate"
    assert t.summary.token_reduction_pct == 88.0

    t.attach_api_usage(prompt_tokens=1500, completion_tokens=200, model="claude-haiku-4-5", actual_cost_usd=0.0025)
    assert t.summary.token_usage.token_source == "api_usage"
    assert t.summary.token_usage.actual_cost_usd == 0.0025


def test_runner_ignores_polluted_pythonpath(tmp_path: Path):
    """Ensure scripts/aro_run.py isolates itself from foreign PYTHONPATH / broken C-extensions."""
    import os
    import subprocess
    import sys

    fake_site = tmp_path / "foreign_py314" / "site-packages"
    (fake_site / "lxml").mkdir(parents=True)
    # Plant a broken shadow lxml module that would crash if PYTHONPATH leaked through
    (fake_site / "lxml" / "__init__.py").write_text("raise ImportError('polluted pythonpath shadow lxml')", encoding="utf-8")

    env = dict(os.environ)
    env["PYTHONPATH"] = str(fake_site)
    runner = Path(__file__).resolve().parent.parent / "scripts" / "aro_run.py"
    proc = subprocess.run(
        [sys.executable, str(runner), "cache", "stats"],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, f"Runner failed under polluted PYTHONPATH: {proc.stderr}"
    data = json.loads(proc.stdout)
    assert "entries" in data


def test_optimizer_retains_short_kpi_stat_cards():
    """Short KPI stat cards whose metric is in the heading must not be dropped or falsely deduplicated."""
    page = ExtractedContent(
        url="https://example.com/about",
        final_url="https://example.com/about",
        title="About Example Corp",
        extraction_method="markdown_negotiated",
        raw_token_estimate=200,
        sections=[
            SectionChunk(
                heading="90% of our business enables positive sustainability impact",
                content="for our customers",
                source_url="https://example.com/about",
            ),
            SectionChunk(
                heading="327,000 employees worldwide across 190 countries",
                content="for our customers",
                source_url="https://example.com/about",
            ),
        ],
    )
    opt = ContextOptimizer(max_tokens=1500)
    ctx = opt.optimize("What is the sustainability impact and employee count?", [page])
    assert "90% of our business enables positive sustainability impact" in ctx.markdown
    assert "327,000 employees worldwide" in ctx.markdown
    assert ctx.kept_sections == 2


def test_detect_conflicts_ignores_corporate_financial_metrics():
    """Distinct corporate financial figures (revenue, order intake, net income) are not product price conflicts."""
    corp_sections = [
        SectionChunk(
            heading="FY2025 Financial Highlights",
            content="Revenue reached €11.6 billion while order intake was €11.4 billion and net income totaled €2.1B.",
            source_url="https://example.com/about",
        ),
        SectionChunk(
            heading="Q1 Outlook",
            content="Free cash flow improved to $1.8 billion; market cap stands at $140 billion.",
            source_url="https://example.com/about",
        ),
    ]
    assert detect_conflicts(corp_sections) == []

    # Actual product pricing differences must still be flagged
    product_sections = [
        SectionChunk(
            heading="Kit Option",
            content="MK4S Kit price is $929.",
            source_url="https://example.com/product",
        ),
        SectionChunk(
            heading="Assembled Option",
            content="MK4S Assembled price is $1,199.",
            source_url="https://example.com/product",
        ),
    ]
    conflicts = detect_conflicts(product_sections)
    assert len(conflicts) == 1
    assert "$929" in conflicts[0].values
    assert "$1,199" in conflicts[0].values


def test_telemetry_records_cpu_and_peak_memory(local_server: str, tmp_path: Path):
    """ResearchPipeline must populate CPU time and peak Python heap memory metrics."""
    pipe = ResearchPipeline(cache_path=tmp_path / "mem.sqlite3", use_cache=False)
    report = pipe.research(f"{local_server}/overview.html", "What is the engine?")
    assert report.telemetry.cpu_time_ms >= 0.0
    assert report.telemetry.peak_memory_kb > 0.0


def test_split_subquestions_and_balanced_packing():
    """Multi-question queries must guarantee section coverage for every sub-question under tight budgets."""
    query = (
        "What are the engine power and torque specifications? "
        "What is the warranty duration? "
        "What is the charging connector type?"
    )
    sqs = split_subquestions(query)
    assert len(sqs) == 3

    # Create 4 verbose engine sections + 1 warranty section + 1 charging section
    sections = [
        SectionChunk(
            heading=f"Engine Power & Torque Details Part {i}",
            content=("Engine power 145 hp torque 205 Nm hybrid powertrain specifications. " * 25),
            source_url="https://example.com/specs",
        )
        for i in range(1, 5)
    ] + [
        SectionChunk(
            heading="Warranty Coverage",
            content="Standard manufacturer warranty duration is 5 years or 100,000 miles.",
            source_url="https://example.com/specs",
        ),
        SectionChunk(
            heading="Charging Port",
            content="Supports Type 2 AC charging connector up to 11 kW.",
            source_url="https://example.com/specs",
        ),
    ]
    page = ExtractedContent(
        url="https://example.com/specs",
        final_url="https://example.com/specs",
        title="Specs",
        extraction_method="html_clean",
        raw_token_estimate=2000,
        sections=sections,
    )
    # Tight budget that cannot fit all 4 engine sections + warranty + charging
    opt = ContextOptimizer(max_tokens=850)
    ctx = opt.optimize(query, [page])
    assert "145 hp" in ctx.markdown
    assert "5 years" in ctx.markdown
    assert "Type 2 AC" in ctx.markdown


def test_pdf_table_extraction():
    """Layout-aligned PDF text with numeric columns must be parsed into clean Markdown tables."""
    sample_layout = """
    Table 1: Benchmark Comparison Results

    Method          HotpotQA    FEVER    ALFWorld
    Standard        28.7        57.1     45.0
    CoT             29.4        56.3     50.0
    ReAct           35.1        64.6     71.0

    This is normal prose paragraph text that should not be converted into a table.
    """
    tables = extract_pdf_tables(sample_layout)
    assert len(tables) == 1
    assert "| Method | HotpotQA | FEVER | ALFWorld |" in tables[0]
    assert "| ReAct | 35.1 | 64.6 | 71.0 |" in tables[0]


def test_js_shell_detection_and_antibot_guard():
    """JS-shell detector must trigger on empty SPA shells and strictly refuse CAPTCHA/anti-bot pages."""
    empty_ext = ExtractedContent(url="https://spa.example", final_url="https://spa.example", sections=[])
    spa_html = '<html><body><div id="root"></div><script src="/app.js"></script></body></html>'
    is_shell, reason = is_empty_js_shell(spa_html, empty_ext)
    assert is_shell is True
    assert "empty_js_shell" in reason

    # Rich static page must NOT trigger browser fallback
    rich_ext = ExtractedContent(
        url="https://docs.example",
        final_url="https://docs.example",
        sections=[SectionChunk(heading="Docs", content="x" * 500, source_url="https://docs.example")],
    )
    is_shell2, reason2 = is_empty_js_shell(spa_html, rich_ext)
    assert is_shell2 is False
    assert reason2 == "sufficient_static_content"

    # Anti-bot / CAPTCHA challenge must NEVER trigger headless browser fallback
    cf_html = '<html><body><div id="root"></div><p>Just a moment... Verify you are human (Turnstile)</p></body></html>'
    is_shell3, reason3 = is_empty_js_shell(cf_html, empty_ext)
    assert is_shell3 is False
    assert reason3 == "blocked_by_antibot_or_auth_guard"


def test_pipeline_js_shell_warning_and_optional_fallback(local_server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Pipeline warns by default on empty JS shells and uses optional fallback only when enabled."""
    url = f"{local_server}/js-shell"

    # Default: browser fallback disabled -> clean warning, no browser invoked
    pipe_off = ResearchPipeline(cache_path=tmp_path / "off.sqlite3", use_cache=False, enable_browser_fallback=False)
    r_off = pipe_off.research(url, "What is the product price?")
    assert any("Empty JS-shell detected" in w for w in r_off.warnings)

    # Enabled: mock headless render returns hydrated HTML
    hydrated_html = (
        "<!doctype html><html><head><title>Hydrated Product</title></head>"
        "<body><main><h1>Hydrated Product</h1>"
        "<p>The official retail price is $499 with a 2-year warranty included.</p></main></body></html>"
    )
    fake_fetch = FetchResult(
        url=url,
        final_url=url,
        status_code=200,
        content_type="text/html; charset=utf-8",
        body=hydrated_html.encode("utf-8"),
        text=hydrated_html,
        format_used="html_browser_fallback",
        wire_bytes=len(hydrated_html),
        decoded_bytes=len(hydrated_html),
        elapsed_ms=120.0,
    )
    monkeypatch.setattr("aro.pipeline.render_with_headless_browser", lambda u, timeout=15.0: (fake_fetch, None))

    pipe_on = ResearchPipeline(cache_path=tmp_path / "on.sqlite3", use_cache=False, enable_browser_fallback=True)
    r_on = pipe_on.research(url, "What is the product price?")
    assert r_on.discovery.preferred_strategy == "html_browser_fallback"
    assert r_on.pages_processed[0]["extraction_method"].startswith("headless_browser+")
    assert "$499" in r_on.optimized_context.markdown


def test_evaluator_rule_and_blind_pairwise_unblinding():
    """Layer 1 rule scorer + Layer 2 blind pairwise judge must normalize markdown and unblind accurately."""
    facts = [
        {"id": "vcpu", "label": "64 vCPU", "patterns": ["64 vcpu"]},
        {"id": "ram", "label": "512 GB RAM", "patterns": ["512 gb"]},
    ]
    score = score_rule_based(
        "Supports up to **64 vCPUs** and 512 GB RAM. Source: https://example.com/pricing",
        facts,
        "https://example.com/pricing",
    )
    assert score.facts_found == 2
    assert score.accuracy_pct == 100.0
    assert score.exact_url_cited is True

    # Blind judge always selects whichever slot contains "EXACT_GROUNDED_ANSWER"
    def fake_judge(prompt: str, system_prompt: str) -> str:
        alpha_part = prompt.split("=== Response Alpha ===")[1].split("=== Response Beta ===")[0]
        winner = "alpha" if "EXACT_GROUNDED_ANSWER" in alpha_part else "beta"
        return json.dumps({
            "alpha": {"completeness": 2 if winner == "alpha" else 1, "faithfulness": 2, "source_accuracy": "exact_url", "missing_info": [], "incorrect_info": []},
            "beta": {"completeness": 2 if winner == "beta" else 1, "faithfulness": 2, "source_accuracy": "exact_url", "missing_info": [], "incorrect_info": []},
            "winner": winner,
            "rationale": "Grounded answer wins.",
        })

    for seed in (1, 2, 3, 42):
        res = evaluate_blind_pairwise(
            target_url="https://example.com/pricing",
            questions=["What are the max vCPUs and RAM?"],
            source_evidence="Max 64 vCPUs and 512 GB RAM.",
            answer_a="Partial answer.",
            answer_b="EXACT_GROUNDED_ANSWER: 64 vCPUs and 512 GB RAM.",
            judge_fn=fake_judge,
            seed=seed,
        )
        assert res.ok is True
        assert res.winner == "b"
        assert res.b_completeness == 2
        assert res.a_completeness == 1


def test_evaluator_human_rubric_export_and_summarize(tmp_path: Path):
    """Layer 3 human rubric export must stay blank on export and accurately unblind once filled."""
    import csv

    csv_path = tmp_path / "rubric.csv"
    map_path = tmp_path / "mapping.json"
    export_human_rubric_csv(
        items=[
            {"id": "q1", "url": "https://a.test", "question": "Q1?", "ground_truth": "fact1", "answer_a": "Normal ans", "answer_b": "ARO ans"},
            {"id": "q2", "url": "https://b.test", "question": "Q2?", "ground_truth": "fact2", "answer_a": "Normal ans 2", "answer_b": "ARO ans 2"},
        ],
        csv_path=csv_path,
        mapping_path=map_path,
        seed=7,
    )
    # Before human fills scores, scored_rows must be 0
    empty_summary = summarize_human_rubric_csv(csv_path, map_path)
    assert empty_summary["total_rows"] == 2
    assert empty_summary["scored_rows"] == 0

    # Simulate human scoring: always give 2/2 and winner to whichever response contains "ARO"
    rows = list(csv.DictReader(csv_path.open("r", encoding="utf-8")))
    for r in rows:
        if "ARO" in r["response_alpha"]:
            r["human_alpha_completeness_0_2"] = "2"
            r["human_alpha_faithfulness_0_2"] = "2"
            r["human_beta_completeness_0_2"] = "1"
            r["human_beta_faithfulness_0_2"] = "2"
            r["human_winner_alpha_beta_tie"] = "alpha"
        else:
            r["human_alpha_completeness_0_2"] = "1"
            r["human_alpha_faithfulness_0_2"] = "2"
            r["human_beta_completeness_0_2"] = "2"
            r["human_beta_faithfulness_0_2"] = "2"
            r["human_winner_alpha_beta_tie"] = "beta"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    filled = summarize_human_rubric_csv(csv_path, map_path)
    assert filled["scored_rows"] == 2
    assert filled["wins"]["b"] == 2
    assert filled["b_completeness_avg"] == 2.0
    assert filled["a_completeness_avg"] == 1.0


def test_mcp_server_protocol_and_tools(local_server: str, tmp_path: Path):
    """Thin stdio MCP server must handle initialize, tools/list, aro_cache_stats, and aro_research."""
    from aro.mcp_server import handle_jsonrpc_message, serve_stdio

    # 1. initialize
    init_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "ai-research-optimizer"

    # 2. notifications/initialized produces no response
    assert handle_jsonrpc_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    # 3. tools/list exposes aro_discover, aro_research, aro_cache_stats
    list_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tool_names = {t["name"] for t in list_resp["result"]["tools"]}
    assert {"aro_discover", "aro_research", "aro_cache_stats"}.issubset(tool_names)

    # 4. tools/call -> aro_research against local mock server
    res_resp = handle_jsonrpc_message({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "aro_research",
            "arguments": {"url": f"{local_server}/markdown-page", "query": "What is the engine and price?"},
        },
    })
    assert res_resp["result"]["isError"] is False
    text = res_resp["result"]["content"][0]["text"]
    assert "ARO Telemetry" in text
    assert "hp" in text

    # 5. stdio framing round-trip
    stdin_buf = io.StringIO(
        json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}) + "\n"
        + json.dumps({
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "aro_cache_stats", "arguments": {"cache_path": str(tmp_path / "mcp.sqlite3")}},
        }) + "\n"
    )
    stdout_buf = io.StringIO()
    assert serve_stdio(stdin_buf, stdout_buf) == 0
    out_lines = [json.loads(line) for line in stdout_buf.getvalue().splitlines() if line.strip()]
    assert len(out_lines) == 2
    assert out_lines[0]["id"] == 10
    assert out_lines[1]["result"]["isError"] is False


def test_public_api_exports_and_semver():
    """All symbols in aro.__all__ must be importable and __version__ must be valid SemVer."""
    import re
    import aro

    assert re.match(r"^\d+\.\d+\.\d+$", aro.__version__)
    for sym in aro.__all__:
        assert hasattr(aro, sym), f"Missing exported symbol: {sym}"




