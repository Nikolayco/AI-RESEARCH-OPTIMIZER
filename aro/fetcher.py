"""Smart Fetch engine with content negotiation, HTTP 304 caching, and fallbacks (Component B)."""

from __future__ import annotations

import re
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from aro.cache import SmartCache, compute_sha256
from aro.models import FetchResult, HttpEvent
from aro.telemetry import TelemetryTracker

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (compatible; AI-Research-Optimizer/0.1; +https://github.com/ai-research-optimizer)"
)

SMART_ACCEPT_HEADER = (
    "text/markdown, text/x-markdown;q=0.95, application/json;q=0.85, "
    "application/xml;q=0.8, text/html;q=0.75, application/pdf;q=0.7, */*;q=0.5"
)

HTML_ONLY_ACCEPT_HEADER = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"


def _detect_format(content_type: str, url: str, body: bytes) -> str:
    ct = (content_type or "").lower()
    path = urlparse(url).path.lower()
    if "text/markdown" in ct or "text/x-markdown" in ct or path.endswith(".md"):
        return "markdown_negotiated"
    if "llms.txt" in path or "llms-full.txt" in path:
        return "llms_txt"
    if "application/pdf" in ct or path.endswith(".pdf") or body[:5] == b"%PDF-":
        return "pdf"
    if "application/json" in ct or path.endswith(".json"):
        return "json_api"
    if any(t in ct for t in ("rss+xml", "atom+xml")) or (
        ("xml" in ct) and (b"<rss" in body[:500] or b"<feed" in body[:500])
    ):
        return "rss"
    if "text/plain" in ct:
        return "plain_text"
    return "html"


def _safe_decode(body: bytes, encoding: str | None) -> str:
    if body[:5] == b"%PDF-":
        return ""
    for enc in [encoding, "utf-8", "latin-1"]:
        if not enc:
            continue
        try:
            return body.decode(enc, errors="replace")
        except LookupError:
            continue
    return body.decode("utf-8", errors="replace")


class SmartFetcher:
    """Adaptive HTTP fetcher supporting Markdown negotiation, ETag/304 cache, and fallbacks."""

    def __init__(
        self,
        cache: SmartCache | None = None,
        telemetry: TelemetryTracker | None = None,
        timeout: float = 15.0,
        max_bytes: int = 8 * 1024 * 1024,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        self.cache = cache or SmartCache(enabled=True)
        self.telemetry = telemetry or TelemetryTracker()
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.user_agent = user_agent
        self._client = httpx.Client(
            http2=True,
            follow_redirects=True,
            timeout=httpx.Timeout(timeout, connect=min(timeout, 8.0)),
            headers={"User-Agent": user_agent, "Accept-Encoding": "br, gzip, deflate"},
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> SmartFetcher:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def head_probe(self, url: str, accept: str = SMART_ACCEPT_HEADER) -> dict[str, Any]:
        """Lightweight HEAD probe to check Content-Type, Content-Length, ETag, and Markdown support."""
        t0 = time.perf_counter()
        try:
            resp = self._client.head(url, headers={"Accept": accept})
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.telemetry.record_http(
                HttpEvent(
                    url=url,
                    method="HEAD",
                    status_code=resp.status_code,
                    wire_bytes=resp.num_bytes_downloaded,
                    decoded_bytes=0,
                    elapsed_ms=round(elapsed_ms, 2),
                    content_type=resp.headers.get("content-type", ""),
                    format_used="head_probe",
                )
            )
            return {
                "ok": resp.status_code < 400,
                "status_code": resp.status_code,
                "final_url": str(resp.url),
                "content_type": resp.headers.get("content-type", ""),
                "content_length": int(resp.headers["content-length"])
                if resp.headers.get("content-length", "").isdigit()
                else None,
                "etag": resp.headers.get("etag"),
                "last_modified": resp.headers.get("last-modified"),
                "markdown_tokens": int(resp.headers["x-markdown-tokens"])
                if resp.headers.get("x-markdown-tokens", "").isdigit()
                else None,
                "content_signal": resp.headers.get("content-signal"),
                "vary": resp.headers.get("vary", ""),
            }
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.telemetry.record_http(
                HttpEvent(
                    url=url,
                    method="HEAD",
                    status_code=0,
                    wire_bytes=0,
                    decoded_bytes=0,
                    elapsed_ms=round(elapsed_ms, 2),
                    error=str(exc),
                )
            )
            return {"ok": False, "status_code": 0, "error": str(exc)}

    def fetch(
        self,
        url: str,
        accept: str = SMART_ACCEPT_HEADER,
        use_cache: bool = True,
        force_revalidate: bool = False,
        extra_headers: dict[str, str] | None = None,
        allow_private_cache: bool = False,
        max_bytes_override: int | None = None,
    ) -> FetchResult:
        """Fetch URL with smart content negotiation, conditional 304 caching, and size safety."""
        cached = self.cache.get(url) if (use_cache and self.cache.enabled) else None

        # 1. Fresh local cache hit (0 HTTP requests, 0 wire bytes!)
        if cached and cached.is_fresh and not force_revalidate:
            self.telemetry.record_http(
                HttpEvent(
                    url=url,
                    method="CACHE",
                    status_code=200,
                    wire_bytes=0,
                    decoded_bytes=0,
                    elapsed_ms=0.1,
                    content_type=cached.content_type,
                    from_cache=True,
                    format_used=cached.format_used,
                )
            )
            self.telemetry.record_cache_reuse(len(cached.body))
            return FetchResult(
                url=url,
                final_url=cached.final_url,
                status_code=200,
                content_type=cached.content_type,
                body=cached.body,
                text=cached.text,
                format_used="cache_local",
                wire_bytes=0,
                decoded_bytes=len(cached.body),
                elapsed_ms=0.1,
                etag=cached.etag,
                last_modified=cached.last_modified,
                cache_control=cached.cache_control,
                content_hash=cached.content_hash,
                from_cache=True,
            )

        # 2. Build request headers including conditional 304 validators when cached entry exists
        headers: dict[str, str] = {"Accept": accept}
        if extra_headers:
            headers.update(extra_headers)
        if cached:
            if cached.etag:
                headers["If-None-Match"] = cached.etag
            if cached.last_modified:
                headers["If-Modified-Since"] = cached.last_modified

        t0 = time.perf_counter()
        try:
            with self._client.stream("GET", url, headers=headers) as resp:
                status = resp.status_code
                ct = resp.headers.get("content-type", "")
                etag = resp.headers.get("etag")
                last_mod = resp.headers.get("last-modified")
                cache_ctrl = resp.headers.get("cache-control")
                xmt_raw = resp.headers.get("x-markdown-tokens", "")
                xmt = int(xmt_raw) if xmt_raw.isdigit() else None

                # HTTP 304 Not Modified -> 0 body bytes transferred!
                if status == 304 and cached:
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    wire_bytes = resp.num_bytes_downloaded
                    self.cache.touch_revalidated(url, etag=etag, last_modified=last_mod)
                    self.telemetry.record_http(
                        HttpEvent(
                            url=url,
                            method="GET",
                            status_code=304,
                            wire_bytes=wire_bytes,
                            decoded_bytes=0,
                            elapsed_ms=round(elapsed_ms, 2),
                            content_type=cached.content_type,
                            from_cache=False,
                            not_modified_304=True,
                            format_used="cache_304",
                        )
                    )
                    self.telemetry.record_cache_reuse(len(cached.body))
                    return FetchResult(
                        url=url,
                        final_url=cached.final_url,
                        status_code=304,
                        content_type=cached.content_type,
                        body=cached.body,
                        text=cached.text,
                        format_used="cache_304",
                        wire_bytes=wire_bytes,
                        decoded_bytes=len(cached.body),
                        elapsed_ms=round(elapsed_ms, 2),
                        etag=etag or cached.etag,
                        last_modified=last_mod or cached.last_modified,
                        cache_control=cache_ctrl or cached.cache_control,
                        content_hash=cached.content_hash,
                        from_cache=True,
                        not_modified_304=True,
                    )

                # Stream with safety byte cap to prevent runaway downloads
                byte_cap = max_bytes_override if max_bytes_override is not None else self.max_bytes
                chunks: list[bytes] = []
                total_read = 0
                truncated = False
                for chunk in resp.iter_bytes(chunk_size=65536):
                    total_read += len(chunk)
                    if total_read > byte_cap:
                        remaining = byte_cap - (total_read - len(chunk))
                        if remaining > 0:
                            chunks.append(chunk[:remaining])
                        truncated = True
                        break
                    chunks.append(chunk)

                body = b"".join(chunks)
                wire_bytes = resp.num_bytes_downloaded or len(body)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                final_url = str(resp.url)

                fmt = _detect_format(ct, final_url, body)
                text = _safe_decode(body, resp.encoding)
                content_hash = compute_sha256(body)

                self.telemetry.record_http(
                    HttpEvent(
                        url=url,
                        method="GET",
                        status_code=status,
                        wire_bytes=wire_bytes,
                        decoded_bytes=len(body),
                        elapsed_ms=round(elapsed_ms, 2),
                        content_type=ct,
                        format_used=fmt,
                        error=f"HTTP {status}" if status >= 400 else None,
                    )
                )

                if status >= 400:
                    return FetchResult(
                        url=url,
                        final_url=final_url,
                        status_code=status,
                        content_type=ct,
                        body=body,
                        text=text[:2000],
                        format_used="error",
                        wire_bytes=wire_bytes,
                        decoded_bytes=len(body),
                        elapsed_ms=round(elapsed_ms, 2),
                        content_hash=content_hash,
                        error=f"HTTP {status}",
                    )

                self.telemetry.record_page_fetched()
                changed = False
                diff_summary: str | None = None
                changed_sections: list[str] = []
                if use_cache and self.cache.enabled and not truncated:
                    _stored, changed, diff_summary, changed_sections = self.cache.put(
                        url=url,
                        final_url=final_url,
                        content_type=ct,
                        format_used=fmt,
                        body=body,
                        text=text,
                        etag=etag,
                        last_modified=last_mod,
                        cache_control=cache_ctrl,
                        request_headers=headers,
                        allow_private=allow_private_cache,
                    )

                return FetchResult(
                    url=url,
                    final_url=final_url,
                    status_code=status,
                    content_type=ct,
                    body=body,
                    text=text,
                    format_used=fmt,
                    wire_bytes=wire_bytes,
                    decoded_bytes=len(body),
                    elapsed_ms=round(elapsed_ms, 2),
                    etag=etag,
                    last_modified=last_mod,
                    cache_control=cache_ctrl,
                    content_hash=content_hash,
                    changed_from_cache=changed,
                    diff_summary=diff_summary,
                    changed_sections=changed_sections,
                    markdown_tokens_header=xmt,
                    error="truncated_at_max_bytes" if truncated else None,
                )

        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.telemetry.record_http(
                HttpEvent(
                    url=url,
                    method="GET",
                    status_code=0,
                    wire_bytes=0,
                    decoded_bytes=0,
                    elapsed_ms=round(elapsed_ms, 2),
                    error=str(exc),
                )
            )
            return FetchResult(
                url=url,
                final_url=url,
                status_code=0,
                content_type="",
                body=b"",
                text="",
                format_used="error",
                wire_bytes=0,
                decoded_bytes=0,
                elapsed_ms=round(elapsed_ms, 2),
                error=str(exc),
            )

    def fetch_with_fallback(
        self,
        url: str,
        alternate_urls: list[str] | None = None,
        use_cache: bool = True,
        force_revalidate: bool = False,
    ) -> FetchResult:
        """Fetch URL with automatic fallback: Markdown negotiation -> HTML-only -> alternate URLs."""
        chain: list[str] = []

        # Attempt 1: Smart content negotiation (Markdown / JSON / HTML)
        res = self.fetch(
            url,
            accept=SMART_ACCEPT_HEADER,
            use_cache=use_cache,
            force_revalidate=force_revalidate,
        )
        chain.append(f"smart_negotiate({res.status_code}:{res.format_used})")
        if res.status_code in (200, 304) and (res.body or res.text):
            # Guard against servers returning 200 with empty/broken markdown
            if res.format_used == "markdown_negotiated" and len(res.text.strip()) < 80:
                chain.append("markdown_too_short_fallback_html")
            else:
                res.fallback_chain = chain
                return res

        # Attempt 2: Some servers reject Accept: text/markdown with 406 or 403 -> retry standard HTML Accept
        if res.status_code in (0, 403, 406, 415) or (
            res.format_used == "markdown_negotiated" and len(res.text.strip()) < 80
        ):
            res2 = self.fetch(
                url,
                accept=HTML_ONLY_ACCEPT_HEADER,
                use_cache=use_cache,
                force_revalidate=force_revalidate,
            )
            chain.append(f"html_accept_fallback({res2.status_code}:{res2.format_used})")
            if res2.status_code in (200, 304) and (res2.body or res2.text):
                res2.fallback_chain = chain
                return res2

        # Attempt 3: Try domain-aware lightweight alternatives (e.g. arXiv abs/html, Shopify .json, etc.)
        candidates = list(alternate_urls or [])
        parsed = urlparse(url)
        if "arxiv.org" in parsed.netloc and parsed.path.startswith("/pdf/"):
            arxiv_id = re.sub(r"\.pdf$", "", parsed.path.split("/pdf/", 1)[1])
            candidates.append(f"https://arxiv.org/abs/{arxiv_id}")
        for alt in candidates:
            if alt == url:
                continue
            res_alt = self.fetch(alt, accept=SMART_ACCEPT_HEADER, use_cache=use_cache)
            chain.append(f"alternate({alt}:{res_alt.status_code})")
            if res_alt.status_code in (200, 304) and (res_alt.body or res_alt.text):
                res_alt.fallback_chain = chain
                return res_alt

        res.fallback_chain = chain
        return res
