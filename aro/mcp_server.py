"""Thin, zero-extra-dependency MCP (Model Context Protocol) stdio server for AI Research Optimizer.

Exposes `aro_discover`, `aro_research`, and `aro_cache_stats` over standard JSON-RPC 2.0 stdio
so MCP-only clients (Claude Desktop, Cursor, Windsurf, Cline, etc.) can invoke ARO directly.

Run via:
    uv run aro-mcp
    # or
    uv run aro mcp
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from aro import __version__
from aro.cache import SmartCache
from aro.pipeline import ResearchPipeline

PROTOCOL_VERSION = "2024-11-05"

TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "aro_discover",
        "description": (
            "Inspect a target URL's robots.txt, llms.txt, sitemap.xml (bounded), native "
            "Accept: text/markdown support, and REST API shortcuts without downloading heavy HTML."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Target HTTP/HTTPS URL to inspect"},
                "check_sitemap": {
                    "type": "boolean",
                    "default": True,
                    "description": "Whether to inspect sitemap.xml (bounded to 256 KB)",
                },
                "use_cache": {"type": "boolean", "default": True},
            },
            "required": ["url"],
        },
    },
    {
        "name": "aro_research",
        "description": (
            "Run AI Research Optimizer's full low-token web research pipeline: smart content "
            "negotiation, structured extraction (JSON-LD, tables, PDFs), ETag/304 smart caching, "
            "balanced multi-question context pruning, and source provenance verification."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Primary target URL"},
                "query": {"type": "string", "description": "Research question(s) to answer"},
                "facets": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional required facets checked for completeness",
                },
                "max_tokens": {
                    "type": "integer",
                    "default": 2800,
                    "description": "Maximum tiktoken budget for optimized Markdown context",
                },
                "max_followups": {
                    "type": "integer",
                    "default": 2,
                    "description": "Max same-domain follow-up pages if facets are missing",
                },
                "revalidate": {
                    "type": "boolean",
                    "default": False,
                    "description": "Force conditional HTTP 304 cache revalidation",
                },
                "browser_fallback": {
                    "type": "boolean",
                    "default": False,
                    "description": "Opt-in headless Playwright fallback strictly for empty JS shells",
                },
                "extra_urls": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional additional URLs to include in the same context",
                },
            },
            "required": ["url", "query"],
        },
    },
    {
        "name": "aro_cache_stats",
        "description": "Return local SQLite SmartCache entry count, database size, and path.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cache_path": {
                    "type": "string",
                    "description": "Optional custom SQLite cache path",
                }
            },
        },
    },
]


def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "aro_discover":
        url = str(arguments["url"])
        check_sitemap = bool(arguments.get("check_sitemap", True))
        use_cache = bool(arguments.get("use_cache", True))
        pipe = ResearchPipeline(use_cache=use_cache)
        profile, telemetry = pipe.discover_only(url, check_sitemap=check_sitemap)
        text = json.dumps({"discovery": profile.to_dict(), "telemetry": telemetry}, indent=2, ensure_ascii=False)
        return {"content": [{"type": "text", "text": text}], "isError": False}

    if name == "aro_research":
        url = str(arguments["url"])
        query = str(arguments["query"])
        facets = arguments.get("facets")
        max_tokens = int(arguments.get("max_tokens", 2800))
        max_followups = int(arguments.get("max_followups", 2))
        revalidate = bool(arguments.get("revalidate", False))
        browser_fallback = bool(arguments.get("browser_fallback", False))
        extra_urls = arguments.get("extra_urls") or []
        pipe = ResearchPipeline(
            max_tokens=max_tokens,
            max_followups=max_followups,
            enable_browser_fallback=browser_fallback,
        )
        report = pipe.research(
            url=url,
            query=query,
            required_facets=facets,
            force_revalidate=revalidate,
            extra_urls=extra_urls,
        )
        t = report.telemetry
        c = report.completeness
        footer = (
            f"\n---\n**ARO Telemetry** | Strategy: `{report.discovery.preferred_strategy}` | "
            f"HTTP: {t.http_requests} (304: {t.http_304_hits}, cache: {t.local_cache_hits}) | "
            f"Wire: {t.wire_bytes:,} B | Tokens (est): {t.payload_tokens_estimated:,} / "
            f"{t.raw_content_tokens_estimated:,} (-{t.token_reduction_pct:.1f}%) | "
            f"Completeness: {c.coverage_ratio:.0%} | Time: {t.total_ms:.0f} ms "
            f"(CPU: {t.cpu_time_ms:.0f} ms, Peak mem: {t.peak_memory_kb:.0f} KB)"
        )
        text = report.optimized_context.markdown + footer
        return {"content": [{"type": "text", "text": text}], "isError": False}

    if name == "aro_cache_stats":
        cache = SmartCache(db_path=arguments.get("cache_path"), enabled=True)
        text = json.dumps(cache.stats(), indent=2, ensure_ascii=False)
        return {"content": [{"type": "text", "text": text}], "isError": False}

    return {
        "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
        "isError": True,
    }


def handle_jsonrpc_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process a single JSON-RPC 2.0 request/notification and return a response dict (or None for notifications)."""
    method = msg.get("method", "")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications have no 'id' and must not receive a response
    if req_id is None and method.startswith("notifications/"):
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "ai-research-optimizer", "version": __version__},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SPEC}}

    if method == "tools/call":
        tool_name = str(params.get("name", ""))
        arguments = params.get("arguments") or {}
        try:
            result = _call_tool(tool_name, arguments)
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Tool execution error: {exc}"}],
                    "isError": True,
                },
            }

    if req_id is None:
        return None

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> int:
    """Run the newline-delimited JSON-RPC 2.0 MCP server loop over stdio."""
    for raw_line in stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            stdout.write(json.dumps(err) + "\n")
            stdout.flush()
            continue

        resp = handle_jsonrpc_message(msg)
        if resp is not None:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0


def main() -> int:
    return serve_stdio()


if __name__ == "__main__":
    raise SystemExit(main())
