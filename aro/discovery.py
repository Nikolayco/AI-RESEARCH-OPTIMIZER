"""Smart Discovery engine: robots.txt, sitemap.xml, llms.txt, Markdown negotiation,
JSON-LD, RSS/Atom, and REST API discovery (Component A)."""

from __future__ import annotations

import re
import urllib.robotparser
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from aro.fetcher import SmartFetcher
from aro.models import DiscoveryProfile


def _get_origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def parse_llms_txt(text: str, base_url: str) -> list[dict[str, str]]:
    """Parse llms.txt markdown link entries: - [Title](URL): Description."""
    links: list[dict[str, str]] = []
    pattern = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)(?:\s*:\s*(.+))?")
    for line in text.splitlines():
        m = pattern.search(line)
        if m:
            title, href, desc = m.group(1).strip(), m.group(2).strip(), (m.group(3) or "").strip()
            links.append({
                "title": title,
                "url": urljoin(base_url, href),
                "description": desc,
            })
    return links


def parse_sitemap_urls(xml_text: str, limit: int = 200) -> tuple[list[str], list[str]]:
    """Parse sitemap XML cleanly, returning (page_urls, child_sitemaps). Handles malformed XML safely."""
    page_urls: list[str] = []
    child_sitemaps: list[str] = []
    if not xml_text or "<" not in xml_text:
        return page_urls, child_sitemaps
    try:
        soup = BeautifulSoup(xml_text, "xml")
        for sm in soup.find_all("sitemap"):
            loc = sm.find("loc")
            if loc and loc.text.strip():
                child_sitemaps.append(loc.text.strip())
        for url_tag in soup.find_all("url"):
            loc = url_tag.find("loc")
            if loc and loc.text.strip():
                page_urls.append(loc.text.strip())
                if len(page_urls) >= limit:
                    break
    except Exception:
        # Regex fallback for partially corrupted sitemaps
        for m in re.finditer(r"<loc>\s*(https?://[^<\s]+)\s*</loc>", xml_text):
            u = m.group(1).strip()
            if u.endswith(".xml") or "sitemap" in u.lower():
                child_sitemaps.append(u)
            else:
                page_urls.append(u)
            if len(page_urls) >= limit:
                break
    return page_urls, child_sitemaps


def detect_rest_api_candidates(url: str, html_text: str = "") -> list[str]:
    """Detect zero-auth lightweight JSON/REST API shortcuts for known platforms & link tags."""
    candidates: list[str] = []
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")

    # Shopify product JSON endpoint (often 10x-50x smaller than full HTML!)
    if "/products/" in path and not path.endswith(".json"):
        candidates.append(f"{parsed.scheme}://{parsed.netloc}{path}.json")

    # arXiv Atom API / abstract shortcut
    if "arxiv.org" in parsed.netloc:
        m = re.search(r"/(?:pdf|abs|html)/([0-9]+\.[0-9]+(?:v\d+)?)", path)
        if m:
            arxiv_id = m.group(1)
            candidates.append(f"https://export.arxiv.org/api/query?id_list={arxiv_id}")
            candidates.append(f"https://arxiv.org/abs/{arxiv_id}")

    # GitHub repository/file raw/API shortcut
    if parsed.netloc == "github.com":
        parts = [p for p in path.split("/") if p]
        if len(parts) == 2:
            candidates.append(f"https://api.github.com/repos/{parts[0]}/{parts[1]}")

    # Inspect HTML for <link rel="alternate" type="application/json"> or WP REST API
    if html_text:
        for m in re.finditer(
            r'<link[^>]+type=["\']application/json["\'][^>]+href=["\']([^"\']+)["\']',
            html_text,
            re.IGNORECASE,
        ):
            candidates.append(urljoin(url, m.group(1)))
        for m in re.finditer(
            r'<link[^>]+rel=["\']https://api\.w\.org/["\'][^>]+href=["\']([^"\']+)["\']',
            html_text,
            re.IGNORECASE,
        ):
            candidates.append(urljoin(url, m.group(1)))

    # Deduplicate preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for c in candidates:
        if c not in seen:
            seen.add(c)
            unique.append(c)
    return unique


def inspect_html_discovery_signals(url: str, html_text: str) -> dict[str, Any]:
    """Extract zero-extra-HTTP discovery signals already present in an HTML page."""
    signals: dict[str, Any] = {
        "has_json_ld": False,
        "rss_feeds": [],
        "api_endpoints": detect_rest_api_candidates(url, html_text),
    }
    if not html_text:
        return signals

    signals["has_json_ld"] = "application/ld+json" in html_text.lower()
    for m in re.finditer(
        r'<link[^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]*href=["\']([^"\']+)["\']',
        html_text,
        re.IGNORECASE,
    ):
        signals["rss_feeds"].append(urljoin(url, m.group(1)))
    for m in re.finditer(
        r'<link[^>]+href=["\']([^"\']+)["\'][^>]*type=["\']application/(?:rss|atom)\+xml["\']',
        html_text,
        re.IGNORECASE,
    ):
        feed = urljoin(url, m.group(1))
        if feed not in signals["rss_feeds"]:
            signals["rss_feeds"].append(feed)
    return signals


class SmartDiscoverer:
    """Discovers the lowest-cost, highest-completeness access path for a target website."""

    def __init__(self, fetcher: SmartFetcher) -> None:
        self.fetcher = fetcher

    def discover(
        self,
        url: str,
        check_robots: bool = True,
        check_llms: bool = True,
        check_sitemap: bool = False,
        check_markdown_probe: bool = True,
        use_cache: bool = True,
    ) -> DiscoveryProfile:
        origin = _get_origin(url)
        profile = DiscoveryProfile(origin=origin, target_url=url)
        profile.api_endpoints = detect_rest_api_candidates(url)

        # 1. robots.txt (cached at domain level, finds sitemaps + checks crawl permission)
        if check_robots:
            robots_url = f"{origin}/robots.txt"
            res = self.fetcher.fetch(robots_url, accept="text/plain, */*", use_cache=use_cache)
            if res.status_code in (200, 304) and res.text:
                profile.robots_url = robots_url
                rp = urllib.robotparser.RobotFileParser()
                rp.parse(res.text.splitlines())
                profile.robots_allowed = rp.can_fetch("*", url)
                delay = rp.crawl_delay("*")
                if delay is not None:
                    profile.crawl_delay = float(delay)
                for line in res.text.splitlines():
                    if line.lower().startswith("sitemap:"):
                        sm = line.split(":", 1)[1].strip()
                        if sm and sm not in profile.sitemaps:
                            profile.sitemaps.append(sm)

        # 2. llms.txt discovery
        if check_llms:
            llms_url = f"{origin}/llms.txt"
            res = self.fetcher.fetch(llms_url, accept="text/markdown, text/plain, */*", use_cache=use_cache)
            if (
                res.status_code in (200, 304)
                and res.text
                and "<html" not in res.text[:300].lower()
                and len(res.text.strip()) > 30
            ):
                profile.llms_txt_url = llms_url
                profile.llms_txt_links = parse_llms_txt(res.text, origin)

        # 3. Markdown content negotiation probe (lightweight HEAD first)
        if check_markdown_probe:
            head = self.fetcher.head_probe(url)
            if head.get("ok"):
                ct = (head.get("content_type") or "").lower()
                if "text/markdown" in ct or "text/x-markdown" in ct:
                    profile.supports_markdown_negotiation = True
                    profile.markdown_token_hint = head.get("markdown_tokens")
                    profile.content_signal = head.get("content_signal")

        # 4. Sitemap inspection (capped at 256 KB to prevent multi-MB enterprise sitemap downloads)
        if check_sitemap:
            sitemap_candidates = list(profile.sitemaps) or [f"{origin}/sitemap.xml"]
            for sm_url in sitemap_candidates[:2]:
                res = self.fetcher.fetch(
                    sm_url,
                    accept="application/xml, text/xml, */*",
                    use_cache=use_cache,
                    max_bytes_override=262_144,
                )
                if res.status_code in (200, 304) and res.text:
                    urls, child_sms = parse_sitemap_urls(res.text, limit=150)
                    profile.candidate_urls.extend(urls)
                    for csm in child_sms[:3]:
                        if csm not in profile.sitemaps:
                            profile.sitemaps.append(csm)
                    if profile.candidate_urls:
                        break

        # 5. Select lowest-cost optimal strategy dynamically
        self._choose_strategy(profile)
        return profile

    def discover_sitemap_urls(self, profile: DiscoveryProfile, query_keywords: list[str], limit: int = 8) -> list[str]:
        """Lazily fetch sitemap(s) (strictly capped at 256 KB) and rank URLs matching missing query facets."""
        origin = profile.origin
        sitemaps_to_try = list(profile.sitemaps) or [f"{origin}/sitemap.xml"]
        found_urls: list[str] = list(profile.candidate_urls)

        if not found_urls:
            for sm_url in sitemaps_to_try[:1]:
                # HEAD check first so multi-MB enterprise sitemaps are skipped cleanly
                head = self.fetcher.head_probe(sm_url, accept="application/xml, text/xml, */*")
                cl = head.get("content_length")
                if cl is not None and cl > 512_000:
                    continue
                res = self.fetcher.fetch(
                    sm_url,
                    accept="application/xml, text/xml, */*",
                    use_cache=True,
                    max_bytes_override=262_144,
                )
                if res.status_code in (200, 304) and res.text:
                    urls, child_sms = parse_sitemap_urls(res.text, limit=200)
                    found_urls.extend(urls)
                    # If sitemap index, follow at most 1 keyword-matching child sitemap (also 256 KB capped)
                    if not urls and child_sms:
                        ranked_children = sorted(
                            child_sms,
                            key=lambda u: sum(1 for kw in query_keywords if kw.lower() in u.lower()),
                            reverse=True,
                        )
                        for child in ranked_children[:1]:
                            chead = self.fetcher.head_probe(child, accept="application/xml, text/xml, */*")
                            if chead.get("content_length") and chead["content_length"] > 512_000:
                                continue
                            cres = self.fetcher.fetch(
                                child,
                                accept="application/xml, text/xml, */*",
                                use_cache=True,
                                max_bytes_override=262_144,
                            )
                            if cres.status_code in (200, 304) and cres.text:
                                curLs, _ = parse_sitemap_urls(cres.text, limit=200)
                                found_urls.extend(curLs)
                    if found_urls:
                        break

        if not found_urls:
            return []

        scored: list[tuple[int, str]] = []
        for u in found_urls:
            ul = u.lower()
            score = sum(2 for kw in query_keywords if kw.lower() in ul)
            if score > 0:
                scored.append((score, u))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [u for _, u in scored[:limit]]

    @staticmethod
    def _choose_strategy(profile: DiscoveryProfile) -> None:
        path = urlparse(profile.target_url).path.lower()
        if profile.supports_markdown_negotiation:
            profile.preferred_strategy = "markdown_negotiated"
            profile.strategy_rationale = "Server natively supports Accept: text/markdown (lowest token & byte cost)"
        elif path.endswith(".pdf") or "/pdf/" in path:
            profile.preferred_strategy = "pdf_selective"
            profile.strategy_rationale = "PDF target: selective query-ranked page extraction (plus metadata API if available)"
        elif any(u.endswith(".json") for u in profile.api_endpoints):
            profile.preferred_strategy = "json_api"
            profile.strategy_rationale = "Structured JSON REST endpoint detected (compact structured payload)"
        elif profile.llms_txt_url and path in ("", "/"):
            profile.preferred_strategy = "llms_txt"
            profile.strategy_rationale = "Root domain exposes llms.txt index for low-cost page routing"
        else:
            profile.preferred_strategy = "html_clean"
            profile.strategy_rationale = "Clean HTML extraction + JSON-LD/table preservation"
