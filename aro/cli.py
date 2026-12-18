"""Command-line interface for AI Research Optimizer (`aro`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aro.cache import SmartCache
from aro.pipeline import ResearchPipeline


def _cmd_discover(args: argparse.Namespace) -> int:
    pipe = ResearchPipeline(cache_path=args.cache_path, use_cache=not args.no_cache, timeout=args.timeout)
    profile, telemetry = pipe.discover_only(args.url, check_sitemap=not args.no_sitemap)
    output = {"discovery": profile.to_dict(), "telemetry": telemetry}
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


def _cmd_research(args: argparse.Namespace) -> int:
    facets = [f.strip() for f in args.facets.split(",")] if args.facets else None
    pipe = ResearchPipeline(
        cache_path=args.cache_path,
        use_cache=not args.no_cache,
        max_tokens=args.max_tokens,
        max_followups=args.max_followups,
        timeout=args.timeout,
        enable_browser_fallback=args.browser_fallback,
    )
    report = pipe.research(
        url=args.url,
        query=args.query,
        required_facets=facets,
        full_discovery=args.full_discovery,
        force_revalidate=args.revalidate,
        extra_urls=args.extra_url or [],
    )
    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(report.optimized_context.markdown)
        t = report.telemetry
        c = report.completeness
        print("\n---")
        print(
            f"**ARO Telemetry** | Strategy: `{report.discovery.preferred_strategy}` | "
            f"HTTP: {t.http_requests} (304: {t.http_304_hits}, cache: {t.local_cache_hits}) | "
            f"Wire: {t.wire_bytes:,} B | Decoded: {t.decoded_bytes:,} B | "
            f"Tokens (est): {t.payload_tokens_estimated:,} / {t.raw_content_tokens_estimated:,} "
            f"(-{t.token_reduction_pct:.1f}%) | Completeness: {c.coverage_ratio:.0%} | "
            f"Time: {t.total_ms:.0f} ms (CPU: {t.cpu_time_ms:.0f} ms, Peak mem: {t.peak_memory_kb:.0f} KB)"
        )
        if report.warnings:
            print("**Warnings:** " + " ; ".join(report.warnings))
    return 0


def _cmd_cache(args: argparse.Namespace) -> int:
    cache = SmartCache(db_path=args.cache_path, enabled=True)
    if args.action == "clear":
        cache.clear()
        print(json.dumps({"status": "cleared", "db_path": str(cache.db_path)}))
    else:
        print(json.dumps(cache.stats(), indent=2))
    return 0


def _cmd_mcp(_args: argparse.Namespace) -> int:
    from aro.mcp_server import serve_stdio

    return serve_stdio()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="aro",
        description="AI Research Optimizer — Low-cost, high-accuracy web research engine for AI agents",
    )
    p.add_argument("--cache-path", type=Path, default=None, help="SQLite cache file path")
    p.add_argument("--no-cache", action="store_true", help="Disable local cache")
    p.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout in seconds")

    sub = p.add_subparsers(dest="command", required=True)

    p_disc = sub.add_parser("discover", help="Inspect robots.txt, sitemap.xml, llms.txt, Markdown support, and APIs")
    p_disc.add_argument("url", help="Target URL")
    p_disc.add_argument("--no-sitemap", action="store_true", help="Skip sitemap fetch")
    p_disc.add_argument("--no-cache", action="store_true", default=argparse.SUPPRESS, help="Disable local cache")
    p_disc.set_defaults(func=_cmd_discover)

    p_res = sub.add_parser("research", help="Run full optimized research pipeline for a URL and query")
    p_res.add_argument("url", help="Primary target URL")
    p_res.add_argument("--query", "-q", required=True, help="Research question(s)")
    p_res.add_argument("--facets", "-f", default=None, help="Comma-separated required facets")
    p_res.add_argument("--max-tokens", type=int, default=2800, help="Token budget for optimized context")
    p_res.add_argument("--max-followups", type=int, default=2, help="Max targeted follow-up pages if facets missing")
    p_res.add_argument("--full-discovery", action="store_true", help="Run full domain discovery probes first")
    p_res.add_argument("--revalidate", action="store_true", help="Force conditional HTTP 304 revalidation")
    p_res.add_argument("--no-cache", action="store_true", default=argparse.SUPPRESS, help="Disable local cache")
    p_res.add_argument("--browser-fallback", action="store_true", help="Enable optional headless-browser fallback strictly for empty JS shells")
    p_res.add_argument("--extra-url", action="append", help="Additional known URL(s) to include")
    p_res.add_argument("--format", choices=["markdown", "json"], default="markdown", help="Output format")
    p_res.set_defaults(func=_cmd_research)

    p_cache = sub.add_parser("cache", help="Inspect or clear the smart cache")
    p_cache.add_argument("action", choices=["stats", "clear"], default="stats", nargs="?")
    p_cache.set_defaults(func=_cmd_cache)

    p_mcp = sub.add_parser("mcp", help="Run thin stdio MCP server exposing aro_discover, aro_research, and aro_cache_stats")
    p_mcp.set_defaults(func=_cmd_mcp)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
