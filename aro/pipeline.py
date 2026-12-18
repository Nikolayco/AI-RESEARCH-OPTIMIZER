"""End-to-end AI Research Optimizer pipeline tying Components A-H together."""

from __future__ import annotations

import time
import tracemalloc
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

from aro.browser_fallback import is_empty_js_shell, render_with_headless_browser
from aro.cache import SmartCache
from aro.completeness import evaluate_completeness, infer_facets_from_query, select_followup_urls
from aro.discovery import SmartDiscoverer, detect_rest_api_candidates, inspect_html_discovery_signals
from aro.extractor import IntelligentExtractor
from aro.fetcher import SmartFetcher
from aro.models import DiscoveryProfile, ExtractedContent, ResearchReport
from aro.optimizer import ContextOptimizer
from aro.telemetry import TelemetryTracker


@contextmanager
def _track_peak_memory():
    """Context manager yielding a callable that returns peak Python heap usage in KB."""
    started = not tracemalloc.is_tracing()
    if started:
        tracemalloc.start()
    try:
        yield lambda: tracemalloc.get_traced_memory()[1] / 1024.0
    finally:
        if started:
            tracemalloc.stop()


def _evidence_body_only(markdown: str) -> str:
    """Exclude the echoed query header so completeness checks only ground on fetched evidence."""
    marker = "## Extracted Relevant Content"
    if marker in markdown:
        return markdown.split(marker, 1)[1]
    return markdown


class ResearchPipeline:
    """Orchestrates Smart Discovery, Smart Fetch, Extraction, Smart Cache,
    Context Optimization, Source Verification, Completeness Check, and Telemetry."""

    def __init__(
        self,
        cache_path: str | Path | None = None,
        use_cache: bool = True,
        max_tokens: int = 2800,
        max_followups: int = 2,
        timeout: float = 15.0,
        model_for_pricing: str = "default",
        enable_browser_fallback: bool = False,
    ) -> None:
        self.use_cache = use_cache
        self.max_tokens = max_tokens
        self.max_followups = max_followups
        self.timeout = timeout
        self.model_for_pricing = model_for_pricing
        self.enable_browser_fallback = enable_browser_fallback
        self.cache = SmartCache(db_path=cache_path, enabled=use_cache)
        self.extractor = IntelligentExtractor()
        self.optimizer = ContextOptimizer(max_tokens=max_tokens)

    def discover_only(self, url: str, check_sitemap: bool = True) -> tuple[DiscoveryProfile, dict]:
        telemetry = TelemetryTracker(model=self.model_for_pricing)
        with SmartFetcher(cache=self.cache, telemetry=telemetry, timeout=self.timeout) as fetcher:
            discoverer = SmartDiscoverer(fetcher)
            profile = discoverer.discover(
                url,
                check_robots=True,
                check_llms=True,
                check_sitemap=check_sitemap,
                check_markdown_probe=True,
                use_cache=self.use_cache,
            )
        return profile, telemetry.to_dict()

    def research(
        self,
        url: str,
        query: str,
        required_facets: list[str] | None = None,
        max_tokens: int | None = None,
        full_discovery: bool = False,
        force_revalidate: bool = False,
        extra_urls: list[str] | None = None,
    ) -> ResearchReport:
        t_total_start = time.perf_counter()
        t_cpu_start = time.process_time()
        telemetry = TelemetryTracker(model=self.model_for_pricing)
        warnings: list[str] = []
        pages_processed: list[dict] = []
        extracted_pages: list[ExtractedContent] = []
        already_fetched: set[str] = set()
        extraction_ms = 0.0

        facets = infer_facets_from_query(query, required_facets)

        with _track_peak_memory() as get_peak_kb, SmartFetcher(
            cache=self.cache, telemetry=telemetry, timeout=self.timeout
        ) as fetcher:
            discoverer = SmartDiscoverer(fetcher)
            parsed = urlparse(url)
            origin = f"{parsed.scheme}://{parsed.netloc}"

            # Step A: Adaptive Smart Discovery
            # Zero-waste design: run full domain probes on explicit request or root URLs;
            # on deep target pages, negotiate directly first and run sitemap/llms lazily if needed!
            if full_discovery or parsed.path in ("", "/"):
                discovery = discoverer.discover(
                    url,
                    check_robots=True,
                    check_llms=True,
                    check_sitemap=False,
                    check_markdown_probe=False,  # primary GET will negotiate directly (saves 1 RTT!)
                    use_cache=self.use_cache,
                )
            else:
                discovery = DiscoveryProfile(
                    origin=origin,
                    target_url=url,
                    api_endpoints=detect_rest_api_candidates(url),
                    preferred_strategy="adaptive_negotiate",
                    strategy_rationale="Direct smart content negotiation (Accept: text/markdown, JSON, HTML) with lazy domain discovery",
                )

            if not discovery.robots_allowed:
                warnings.append(f"robots.txt disallows crawling {url}; proceeding with caution or user-directed single fetch.")

            # Step B: Smart Fetch primary target (try lightweight JSON API shortcut for Shopify/known APIs first!)
            primary_target = url
            alt_urls: list[str] = []
            json_shortcuts = [u for u in discovery.api_endpoints if u.endswith(".json")]
            if json_shortcuts:
                # Test Shopify/REST JSON shortcut — often 10x-30x smaller than HTML!
                json_res = fetcher.fetch(
                    json_shortcuts[0],
                    accept="application/json, */*",
                    use_cache=self.use_cache,
                    force_revalidate=force_revalidate,
                )
                if json_res.status_code in (200, 304) and json_res.format_used in ("json_api", "cache_local", "cache_304"):
                    already_fetched.add(json_shortcuts[0])
                    t_ex = time.perf_counter()
                    ext_json = self.extractor.extract(json_res)
                    extraction_ms += (time.perf_counter() - t_ex) * 1000.0
                    extracted_pages.append(ext_json)
                    pages_processed.append(self._page_summary(json_res, ext_json))
                    discovery.preferred_strategy = "json_api"
                    discovery.strategy_rationale = f"Used lightweight REST JSON endpoint {json_shortcuts[0]} ({json_res.wire_bytes} wire bytes)"
                    # Check if JSON alone satisfies all facets before downloading heavy HTML!
                    opt_pre = self.optimizer.optimize(query, extracted_pages, facets, max_tokens=max_tokens or self.max_tokens)
                    comp_pre = evaluate_completeness(facets, _evidence_body_only(opt_pre.markdown))
                    if comp_pre.is_complete:
                        primary_target = ""  # Skip heavy HTML entirely!
                else:
                    alt_urls.extend(discovery.api_endpoints)
            else:
                alt_urls.extend(discovery.api_endpoints)

            if primary_target:
                fetch_res = fetcher.fetch_with_fallback(
                    primary_target,
                    alternate_urls=alt_urls,
                    use_cache=self.use_cache,
                    force_revalidate=force_revalidate,
                )
                already_fetched.add(primary_target)
                already_fetched.add(fetch_res.final_url)

                if fetch_res.format_used == "markdown_negotiated":
                    discovery.supports_markdown_negotiation = True
                    discovery.markdown_token_hint = fetch_res.markdown_tokens_header
                    discovery.preferred_strategy = "markdown_negotiated"
                    discovery.strategy_rationale = "Native Accept: text/markdown response received directly"

                if fetch_res.error and fetch_res.format_used == "error":
                    warnings.append(f"Primary fetch failed for {primary_target}: {fetch_res.error}")
                    # Try lazy domain discovery (llms.txt / rss / sitemap) as fallback!
                    lazy_disc = discoverer.discover(
                        url,
                        check_robots=True,
                        check_llms=True,
                        check_sitemap=True,
                        check_markdown_probe=False,
                        use_cache=self.use_cache,
                    )
                    discovery.llms_txt_url = lazy_disc.llms_txt_url
                    discovery.llms_txt_links = lazy_disc.llms_txt_links
                    discovery.sitemaps = lazy_disc.sitemaps
                    discovery.candidate_urls = lazy_disc.candidate_urls
                else:
                    if fetch_res.format_used == "html":
                        sig = inspect_html_discovery_signals(fetch_res.final_url, fetch_res.text)
                        discovery.has_json_ld = sig["has_json_ld"]
                        discovery.rss_feeds = sig["rss_feeds"]
                        for ep in sig["api_endpoints"]:
                            if ep not in discovery.api_endpoints:
                                discovery.api_endpoints.append(ep)

                    t_ex = time.perf_counter()
                    ext = self.extractor.extract(fetch_res)

                    # Strictly gated optional headless-browser fallback for empty client-side JS shells
                    if fetch_res.format_used == "html" and fetch_res.status_code == 200:
                        js_shell, js_reason = is_empty_js_shell(fetch_res.text, ext)
                        if js_shell:
                            if self.enable_browser_fallback:
                                rendered_res, render_err = render_with_headless_browser(
                                    fetch_res.final_url, timeout=self.timeout
                                )
                                if rendered_res is not None:
                                    fetch_res = rendered_res
                                    ext = self.extractor.extract(fetch_res)
                                    ext.extraction_method = f"headless_browser+{ext.extraction_method}"
                                    discovery.preferred_strategy = "html_browser_fallback"
                                    discovery.strategy_rationale = f"Empty JS shell ({js_reason}); rendered via optional headless browser"
                                elif render_err:
                                    warnings.append(f"Browser fallback skipped ({js_reason}): {render_err}")
                            else:
                                warnings.append(
                                    f"Empty JS-shell detected ({js_reason}); re-run with --browser-fallback if optional Playwright is installed."
                                )

                    # Tag changed sections when cache detected content modification
                    if fetch_res.changed_from_cache and fetch_res.changed_sections:
                        changed_blob = "\n".join(fetch_res.changed_sections).lower()
                        for sec in ext.sections:
                            if any(line.strip().lower() in changed_blob for line in sec.content.splitlines() if len(line.strip()) > 20):
                                sec.is_changed = True
                        if fetch_res.diff_summary:
                            warnings.append(fetch_res.diff_summary)
                    extraction_ms += (time.perf_counter() - t_ex) * 1000.0
                    extracted_pages.append(ext)
                    pages_processed.append(self._page_summary(fetch_res, ext))

            # Optional caller-supplied extra URLs
            for eu in extra_urls or []:
                if eu in already_fetched:
                    continue
                eres = fetcher.fetch_with_fallback(eu, use_cache=self.use_cache, force_revalidate=force_revalidate)
                already_fetched.add(eu)
                already_fetched.add(eres.final_url)
                if eres.format_used != "error":
                    t_ex = time.perf_counter()
                    eext = self.extractor.extract(eres)
                    extraction_ms += (time.perf_counter() - t_ex) * 1000.0
                    extracted_pages.append(eext)
                    pages_processed.append(self._page_summary(eres, eext))

            # Step E + G: Optimize & Check Completeness -> targeted follow-up if facets are missing!
            t_opt = time.perf_counter()
            opt_ctx = self.optimizer.optimize(query, extracted_pages, facets, max_tokens=max_tokens or self.max_tokens)
            completeness = evaluate_completeness(facets, _evidence_body_only(opt_ctx.markdown))
            optimization_ms = (time.perf_counter() - t_opt) * 1000.0

            followup_tried: list[str] = []
            if not completeness.is_complete and self.max_followups > 0:
                followups = select_followup_urls(
                    completeness.missing_facets,
                    extracted_pages,
                    discovery,
                    already_fetched,
                    max_urls=self.max_followups,
                )
                # If no in-page links matched missing facets, lazily inspect llms.txt & sitemap!
                if not followups and not discovery.llms_txt_links and not discovery.candidate_urls:
                    sm_urls = discoverer.discover_sitemap_urls(discovery, completeness.missing_facets, limit=self.max_followups)
                    followups = [u for u in sm_urls if u not in already_fetched][: self.max_followups]

                for fu in followups:
                    followup_tried.append(fu)
                    fres = fetcher.fetch_with_fallback(fu, use_cache=self.use_cache)
                    already_fetched.add(fu)
                    already_fetched.add(fres.final_url)
                    if fres.format_used != "error":
                        t_ex = time.perf_counter()
                        fext = self.extractor.extract(fres)
                        extraction_ms += (time.perf_counter() - t_ex) * 1000.0
                        extracted_pages.append(fext)
                        pages_processed.append(self._page_summary(fres, fext))

                if followup_tried:
                    t_opt2 = time.perf_counter()
                    opt_ctx = self.optimizer.optimize(query, extracted_pages, facets, max_tokens=max_tokens or self.max_tokens)
                    completeness = evaluate_completeness(facets, _evidence_body_only(opt_ctx.markdown), followup_urls_tried=followup_tried)
                    optimization_ms += (time.perf_counter() - t_opt2) * 1000.0

            if not completeness.is_complete:
                warnings.append(
                    f"Incomplete facet coverage ({completeness.coverage_ratio:.0%}); missing: {', '.join(completeness.missing_facets)}"
                )

            telemetry.set_payload_tokens(opt_ctx.raw_token_estimate, opt_ctx.token_estimate)
            total_ms = (time.perf_counter() - t_total_start) * 1000.0
            cpu_time_ms = (time.process_time() - t_cpu_start) * 1000.0
            peak_memory_kb = get_peak_kb()
            summary = telemetry.finalize(
                extraction_ms,
                optimization_ms,
                total_ms,
                cpu_time_ms=cpu_time_ms,
                peak_memory_kb=peak_memory_kb,
            )

        return ResearchReport(
            query=query,
            target_url=url,
            discovery=discovery,
            optimized_context=opt_ctx,
            completeness=completeness,
            telemetry=summary,
            pages_processed=pages_processed,
            warnings=warnings,
        )

    @staticmethod
    def _page_summary(fetch, ext: ExtractedContent) -> dict:
        return {
            "url": fetch.url,
            "final_url": fetch.final_url,
            "status_code": fetch.status_code,
            "format_used": fetch.format_used,
            "extraction_method": ext.extraction_method,
            "wire_bytes": fetch.wire_bytes,
            "decoded_bytes": fetch.decoded_bytes,
            "from_cache": fetch.from_cache,
            "not_modified_304": fetch.not_modified_304,
            "changed_from_cache": fetch.changed_from_cache,
            "raw_tokens_estimated": ext.raw_token_estimate,
            "sections_extracted": len(ext.sections),
            "tables_extracted": len(ext.tables),
            "title": ext.title,
            "published_date": ext.published_date,
            "modified_date": ext.modified_date,
        }
