#!/usr/bin/env python3
"""Run all 10 Advanced Edge-Case & Resilience Scenarios (Section 8).

Scenarios:
1. Same site researched a second time (local fresh cache + HTTP 304 Not Modified on live ETag site)
2. Changed page re-researched (live hash mutation + section-level delta diff)
3. Very large web page (RFC 9110 — 1.18 MB HTML)
4. Image-heavy web page (Apple MacBook Air / Wikimedia — extracts metadata without downloading images)
5. Large multi-page PDF (arXiv ReAct 33-page PDF, 633 KB)
6. Table-heavy web page (Cloudflare Workers Limits + Prusa MK4S comparison tables)
7. Wrong or missing sitemap (corrupted XML & 404 sitemap fallback)
8. Website without Markdown support (Renault UK -> clean HTML + JSON-LD + <dl> fallback)
9. Access block (403 Forbidden & 429 Too Many Requests -> clean fallback & honest reporting)
10. Slow server (controlled latency & timeout resilience)
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aro.pipeline import ResearchPipeline  # noqa: E402

RESULTS_DIR = ROOT / "benchmarks" / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)


class _EdgeServerState:
    page_ver = 1
    slow_delay = 2.5


class _EdgeHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return

    def do_HEAD(self):
        self.do_GET(send_body=False)

    def do_GET(self, send_body: bool = True):
        if self.path == "/mutable":
            etag = f'"v{_EdgeServerState.page_ver}"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.end_headers()
                return
            if _EdgeServerState.page_ver == 1:
                body = (
                    "<html><head><title>Pricing</title></head><body><main>"
                    "<h1>Cloud Service</h1>"
                    "<p>Standard tier includes 4 vCPU, 8GB RAM, and NVMe SSD.</p>"
                    "<p>Monthly price: $29/month.</p>"
                    "</main></body></html>"
                ).encode()
            else:
                body = (
                    "<html><head><title>Pricing</title></head><body><main>"
                    "<h1>Cloud Service</h1>"
                    "<p>Standard tier includes 4 vCPU, 8GB RAM, and NVMe SSD.</p>"
                    "<p>Monthly price: $39/month (updated Q4 2026).</p>"
                    "</main></body></html>"
                ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("ETag", etag)
            self.end_headers()
            if send_body:
                self.wfile.write(body)
            return

        if self.path == "/sitemap.xml":
            # Broken / malformed XML sitemap
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.end_headers()
            if send_body:
                self.wfile.write(b"<urlset><url><loc>BROKEN_XML_NO_CLOSING_TAG")
            return

        if self.path == "/broken-sitemap-site":
            body = (
                "<html><head><title>Resilient Product</title></head><body><main>"
                "<h1>Resilient Product</h1><p>Price: $199. Specs: 500W motor.</p>"
                "<a href='/warranty-info'>Warranty details</a></main></body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            if send_body:
                self.wfile.write(body)
            return

        if self.path == "/warranty-info":
            body = b"<html><body><main><h1>Warranty</h1><p>3-year international warranty and free 30-day shipping returns.</p></main></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            if send_body:
                self.wfile.write(body)
            return

        if self.path == "/slow-ok":
            time.sleep(1.5)
            body = b"<html><body><main><h1>Slow Origin</h1><p>Latency test payload: SLA 99.95% uptime.</p></main></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            if send_body:
                self.wfile.write(body)
            return

        if self.path == "/slow-timeout":
            time.sleep(4.5)
            self.send_response(200)
            self.end_headers()
            return

        self.send_response(404)
        self.end_headers()


def run_advanced_suite() -> dict[str, Any]:
    server = HTTPServer(("127.0.0.1", 0), _EdgeHandler)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()

    scenarios: list[dict[str, Any]] = []

    try:
        with tempfile.TemporaryDirectory(prefix="aro_adv_") as tmp:
            cache_db = Path(tmp) / "adv_cache.sqlite3"

            # 1. Same site researched a second time (Live ETag + Last-Modified: MIT OCW)
            pipe = ResearchPipeline(cache_path=cache_db, use_cache=True, max_followups=0)
            u_mit = "https://ocw.mit.edu/courses/6-0001-introduction-to-computer-science-and-programming-in-python-fall-2016/"
            q_mit = "Who are the instructors and what language is taught?"
            r_cold = pipe.research(u_mit, q_mit)
            r_warm = pipe.research(u_mit, q_mit)
            r_304 = pipe.research(u_mit, q_mit, force_revalidate=True)
            scenarios.append({
                "id": "adv_01_repeat_visit_cache_and_304",
                "name": "Same site researched 2nd time (Local Cache + Live HTTP 304)",
                "target": u_mit,
                "passed": (r_warm.telemetry.wire_bytes == 0 and r_warm.telemetry.local_cache_hits >= 1 and r_304.telemetry.http_304_hits >= 1),
                "metrics": {
                    "cold_wire_bytes": r_cold.telemetry.wire_bytes,
                    "cold_ms": r_cold.telemetry.total_ms,
                    "warm_local_wire_bytes": r_warm.telemetry.wire_bytes,
                    "warm_local_ms": r_warm.telemetry.total_ms,
                    "warm_cache_bytes_reused": r_warm.telemetry.cache_bytes_reused,
                    "revalidate_304_hits": r_304.telemetry.http_304_hits,
                    "revalidate_wire_bytes": r_304.telemetry.wire_bytes,
                    "revalidate_ms": r_304.telemetry.total_ms,
                },
            })

            # 2. Changed page re-researched (v1 -> v2 mutation + section diff)
            _EdgeServerState.page_ver = 1
            r_v1 = pipe.research(f"{base}/mutable", "What is the monthly price?", required_facets=["price"])
            _EdgeServerState.page_ver = 2
            r_v2 = pipe.research(f"{base}/mutable", "What is the monthly price?", required_facets=["price"], force_revalidate=True)
            scenarios.append({
                "id": "adv_02_changed_page_delta",
                "name": "Changed page re-research (SHA-256 & section delta detection)",
                "target": f"{base}/mutable",
                "passed": (
                    "$29" in r_v1.optimized_context.markdown
                    and "$39" in r_v2.optimized_context.markdown
                    and r_v2.pages_processed[0]["changed_from_cache"] is True
                ),
                "metrics": {
                    "v1_contains_29": "$29" in r_v1.optimized_context.markdown,
                    "v2_contains_39": "$39" in r_v2.optimized_context.markdown,
                    "change_detected": r_v2.pages_processed[0]["changed_from_cache"],
                    "warnings": r_v2.warnings,
                },
            })

            # 3. Very large web page (RFC 9110 — 1.18 MB HTML!)
            pipe_nc = ResearchPipeline(cache_path=cache_db, use_cache=False, max_followups=0)
            u_rfc = "https://www.rfc-editor.org/rfc/rfc9110.html"
            r_rfc = pipe_nc.research(u_rfc, "What does HTTP 304 Not Modified mean and how do ETag and If-None-Match work?", max_tokens=2200)
            scenarios.append({
                "id": "adv_03_very_large_page",
                "name": "Very large web page (RFC 9110 — 1.18 MB HTML)",
                "target": u_rfc,
                "passed": (
                    r_rfc.telemetry.decoded_bytes > 1_000_000
                    and r_rfc.telemetry.token_reduction_pct > 95.0
                    and "304" in r_rfc.optimized_context.markdown
                ),
                "metrics": {
                    "wire_bytes": r_rfc.telemetry.wire_bytes,
                    "decoded_bytes": r_rfc.telemetry.decoded_bytes,
                    "raw_tokens_est": r_rfc.telemetry.raw_content_tokens_estimated,
                    "opt_tokens_est": r_rfc.telemetry.payload_tokens_estimated,
                    "token_reduction_pct": r_rfc.telemetry.token_reduction_pct,
                    "total_ms": r_rfc.telemetry.total_ms,
                },
            })

            # 4. Image-heavy page (Wikimedia Commons Main Page)
            u_img = "https://commons.wikimedia.org/wiki/Main_Page"
            r_img = pipe_nc.research(u_img, "What is Wikimedia Commons and how many freely usable media files does it host?", max_tokens=1800)
            scenarios.append({
                "id": "adv_04_image_heavy_page",
                "name": "Image-heavy page (Wikimedia Commons — zero binary image downloads)",
                "target": u_img,
                "passed": (r_img.telemetry.http_requests == 1 and r_img.telemetry.token_reduction_pct > 85.0),
                "metrics": {
                    "http_requests": r_img.telemetry.http_requests,
                    "wire_bytes": r_img.telemetry.wire_bytes,
                    "decoded_bytes": r_img.telemetry.decoded_bytes,
                    "raw_tokens_est": r_img.telemetry.raw_content_tokens_estimated,
                    "opt_tokens_est": r_img.telemetry.payload_tokens_estimated,
                    "token_reduction_pct": r_img.telemetry.token_reduction_pct,
                    "total_ms": r_img.telemetry.total_ms,
                },
            })

            # 5. Large multi-page PDF (arXiv ReAct — 33 pages, 633 KB)
            u_pdf = "https://arxiv.org/pdf/2210.03629"
            r_pdf = pipe_nc.research(u_pdf, "What are the ALFWorld and WebShop results in ReAct?", max_tokens=2000)
            scenarios.append({
                "id": "adv_05_large_pdf",
                "name": "Large multi-page PDF (arXiv ReAct — 33 pages, selective paging)",
                "target": u_pdf,
                "passed": (
                    r_pdf.pages_processed[0]["format_used"] == "pdf"
                    and r_pdf.telemetry.token_reduction_pct > 90.0
                    and "34%" in r_pdf.optimized_context.markdown
                ),
                "metrics": {
                    "wire_bytes": r_pdf.telemetry.wire_bytes,
                    "raw_pdf_tokens_est": r_pdf.telemetry.raw_content_tokens_estimated,
                    "opt_tokens_est": r_pdf.telemetry.payload_tokens_estimated,
                    "token_reduction_pct": r_pdf.telemetry.token_reduction_pct,
                    "kept_sections": r_pdf.optimized_context.kept_sections,
                    "dropped_sections": r_pdf.optimized_context.dropped_sections,
                    "total_ms": r_pdf.telemetry.total_ms,
                },
            })

            # 6. Table-heavy page (Cloudflare Workers Limits)
            u_tbl = "https://developers.cloudflare.com/workers/platform/limits/"
            r_tbl = pipe_nc.research(u_tbl, "Compare Workers Free vs Paid CPU time, memory, and subrequest limits", max_tokens=2000)
            has_md_table = "| --- |" in r_tbl.optimized_context.markdown or "|---" in r_tbl.optimized_context.markdown
            scenarios.append({
                "id": "adv_06_table_heavy_page",
                "name": "Table-heavy documentation page (Cloudflare Workers Limits)",
                "target": u_tbl,
                "passed": (has_md_table and "128 MB" in r_tbl.optimized_context.markdown and "10 ms" in r_tbl.optimized_context.markdown),
                "metrics": {
                    "format_used": r_tbl.pages_processed[0]["format_used"],
                    "markdown_table_preserved": has_md_table,
                    "wire_bytes": r_tbl.telemetry.wire_bytes,
                    "opt_tokens_est": r_tbl.telemetry.payload_tokens_estimated,
                    "total_ms": r_tbl.telemetry.total_ms,
                },
            })

            # 7. Wrong or missing sitemap (corrupted XML -> graceful link fallback)
            pipe_sm = ResearchPipeline(cache_path=cache_db, use_cache=False, max_followups=2)
            r_sm = pipe_sm.research(
                f"{base}/broken-sitemap-site",
                "What is the price, specs, and warranty?",
                required_facets=["price", "specifications", "warranty_shipping"],
                full_discovery=True,
            )
            scenarios.append({
                "id": "adv_07_broken_sitemap_resilience",
                "name": "Corrupted/missing sitemap resilience with in-page link fallback",
                "target": f"{base}/broken-sitemap-site",
                "passed": (r_sm.completeness.is_complete and "3-year" in r_sm.optimized_context.markdown),
                "metrics": {
                    "completeness_ratio": r_sm.completeness.coverage_ratio,
                    "followups_tried": r_sm.completeness.followup_urls_tried,
                    "warranty_recovered": "3-year" in r_sm.optimized_context.markdown,
                },
            })

            # 8. Site without Markdown support (Renault UK)
            u_nomd = "https://www.renault.co.uk/hybrid-cars/clio/specifications.html"
            r_nomd = pipe_nc.research(u_nomd, "What are the engine power and boot volume?", required_facets=["engine", "trunk_volume"])
            scenarios.append({
                "id": "adv_08_no_markdown_fallback",
                "name": "Site without native Markdown (Renault UK -> clean HTML + <dl> specs)",
                "target": u_nomd,
                "passed": (
                    not r_nomd.discovery.supports_markdown_negotiation
                    and r_nomd.pages_processed[0]["format_used"] == "html"
                    and "254" in r_nomd.optimized_context.markdown
                    and "145" in r_nomd.optimized_context.markdown
                ),
                "metrics": {
                    "format_used": r_nomd.pages_processed[0]["format_used"],
                    "wire_bytes": r_nomd.telemetry.wire_bytes,
                    "raw_tokens_est": r_nomd.telemetry.raw_content_tokens_estimated,
                    "opt_tokens_est": r_nomd.telemetry.payload_tokens_estimated,
                    "token_reduction_pct": r_nomd.telemetry.token_reduction_pct,
                },
            })

            # 9. Access block (real 403 & 429 sites -> graceful fallback & honest reporting, no CAPTCHA bypass)
            u_403 = "https://frame.work/products/laptop13-diy-amd-7040"
            u_429 = "https://store.arduino.cc/products/arduino-uno-r4-wifi"
            r_403 = pipe_nc.research(u_403, "What are the laptop specs?")
            r_429 = pipe_nc.research(u_429, "What are the Arduino UNO R4 WiFi specs?")
            scenarios.append({
                "id": "adv_09_access_block_403_429",
                "name": "Access blocks (Real 403 Forbidden & 429 Rate Limit — honest failure reporting)",
                "target": f"{u_403} | {u_429}",
                "passed": (bool(r_403.warnings) and bool(r_429.warnings)),
                "metrics": {
                    "framework_warnings": r_403.warnings,
                    "framework_http_requests": r_403.telemetry.http_requests,
                    "arduino_warnings": r_429.warnings,
                    "arduino_http_requests": r_429.telemetry.http_requests,
                },
            })

            # 10. Slow server (succeeds within timeout vs clean abort when exceeding timeout)
            pipe_slow = ResearchPipeline(cache_path=cache_db, use_cache=False, timeout=2.5, max_followups=0)
            r_slow_ok = pipe_slow.research(f"{base}/slow-ok", "What is the SLA uptime?")
            r_slow_to = pipe_slow.research(f"{base}/slow-timeout", "What is on this page?")
            scenarios.append({
                "id": "adv_10_slow_server_timeout",
                "name": "Slow server handling (tolerates moderate lag, cleanly aborts on hard timeout)",
                "target": f"{base}/slow-ok | {base}/slow-timeout",
                "passed": ("99.95%" in r_slow_ok.optimized_context.markdown and bool(r_slow_to.warnings)),
                "metrics": {
                    "slow_ok_ms": r_slow_ok.telemetry.total_ms,
                    "slow_ok_extracted": "99.95%" in r_slow_ok.optimized_context.markdown,
                    "slow_timeout_ms": r_slow_to.telemetry.total_ms,
                    "slow_timeout_warnings": r_slow_to.warnings,
                },
            })

    finally:
        server.shutdown()

    passed_count = sum(1 for s in scenarios if s["passed"])
    summary = {
        "total_scenarios": len(scenarios),
        "passed": passed_count,
        "failed": len(scenarios) - passed_count,
        "scenarios": scenarios,
    }
    out_path = RESULTS_DIR / "advanced_tests_results.json"
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"\nSaved to {out_path}")
    return summary


if __name__ == "__main__":
    run_advanced_suite()
