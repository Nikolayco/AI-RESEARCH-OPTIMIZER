"""Optional headless-browser fallback strictly gated to empty JS-shell detection (V0.3).

Design rules:
- Opt-in only (disabled by default; never adds startup latency or mandatory Playwright dependency).
- Triggered ONLY when an HTTP 200 HTML response is detected as an empty client-side JS shell.
- Hard safety gate: NEVER runs on or attempts to bypass CAPTCHAs, anti-bot challenges, or login walls.
- Blocks images, media, fonts, and stylesheets during rendering to minimize wire transfer.
"""

from __future__ import annotations

import hashlib
import re
import time

from aro.models import ExtractedContent, FetchResult

JS_SHELL_MARKER_RE = re.compile(
    r'(<div\s+id=["\'](?:root|app|__next|__nuxt|svelte|mount)["\']'
    r'|__NEXT_DATA__|window\.__NUXT__|ng-version=|app-root'
    r'|enable javascript|javascript (?:is )?required|you need to enable javascript)',
    re.IGNORECASE,
)

ANTI_BOT_OR_AUTH_RE = re.compile(
    r'(captcha|recaptcha|hcaptcha|turnstile|cf-challenge|challenge-platform|'
    r'verify you are human|just a moment\.\.\.|checking your browser|'
    r'access denied|please sign in to continue|bot detection)',
    re.IGNORECASE,
)


def is_empty_js_shell(html: str, extracted: ExtractedContent) -> tuple[bool, str]:
    """Return (True, reason) strictly when an HTML page is an empty client-side JS shell
    and NOT a CAPTCHA, anti-bot challenge, or authentication wall."""
    if not html or len(html) < 40:
        return False, "empty_or_non_html"

    # Hard safety gate: never trigger headless browser on anti-bot/CAPTCHA/auth pages
    if ANTI_BOT_OR_AUTH_RE.search(html):
        return False, "blocked_by_antibot_or_auth_guard"

    extracted_chars = sum(len(s.content) for s in extracted.sections)
    if extracted_chars >= 350 and len(extracted.sections) >= 1:
        return False, "sufficient_static_content"

    has_marker = bool(JS_SHELL_MARKER_RE.search(html))
    script_count = len(re.findall(r"<script\b", html, re.IGNORECASE))
    if has_marker:
        return True, f"empty_js_shell_marker_detected (extracted_chars={extracted_chars}, scripts={script_count})"
    if script_count >= 4 and extracted_chars < 150:
        return True, f"script_heavy_empty_body (extracted_chars={extracted_chars}, scripts={script_count})"
    return False, "not_js_shell"


def render_with_headless_browser(
    url: str,
    timeout: float = 20.0,
) -> tuple[FetchResult | None, str | None]:
    """Optionally render a JS-shell URL using Playwright Chromium with binary assets blocked.

    Returns (FetchResult, None) on success or (None, error_message) on skip/failure.
    """
    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
    except ImportError:
        return (
            None,
            "Optional dependency 'playwright' is not installed. "
            "Install with: uv pip install playwright && playwright install chromium",
        )

    t0 = time.perf_counter()
    blocked_types = {"image", "media", "font", "stylesheet"}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
            )
            page = context.new_page()
            page.route(
                "**/*",
                lambda route: route.abort()
                if route.request.resource_type in blocked_types
                else route.continue_(),
            )
            resp = page.goto(url, wait_until="networkidle", timeout=int(timeout * 1000))
            final_url = page.url
            status_code = resp.status if resp else 200
            html = page.content()
            browser.close()
    except Exception as exc:
        return None, f"Headless browser render failed: {exc}"

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    if ANTI_BOT_OR_AUTH_RE.search(html):
        return None, "Headless render encountered anti-bot/CAPTCHA challenge; refusing to bypass."

    body_bytes = html.encode("utf-8", errors="replace")
    return (
        FetchResult(
            url=url,
            final_url=final_url,
            status_code=status_code,
            content_type="text/html; charset=utf-8",
            body=body_bytes,
            text=html,
            format_used="html_browser_fallback",
            wire_bytes=len(body_bytes),
            decoded_bytes=len(body_bytes),
            elapsed_ms=elapsed_ms,
            content_hash=hashlib.sha256(body_bytes).hexdigest(),
            fallback_chain=["html_js_shell", "headless_browser"],
        ),
        None,
    )
