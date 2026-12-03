"""Completeness Checker & Targeted Follow-up URL Selector (Component G)."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from aro.models import CompletenessReport, DiscoveryProfile, ExtractedContent, FacetStatus
from aro.optimizer import expand_query_terms, tokenize_terms

# Common domain-facet keywords to detect implicit multi-part requirements from a query
FACET_HINTS: dict[str, list[str]] = {
    "engine": ["engine", "motor", "powertrain", "horse", "hp", "kw", "tce", "hybrid"],
    "transmission": ["transmission", "gearbox", "şanzıman", "sanziman", "automatic", "manual", "speed"],
    "fuel_consumption": ["fuel", "yakıt", "yakit", "consumption", "tüketim", "tuketim", "mpg", "wltp", "l/100", "co2"],
    "trunk_volume": ["bagaj", "trunk", "boot", "cargo", "luggage", "hacmi", "litres", "liters"],
    "price": ["price", "fiyat", "pricing", "cost", "fee", "rate", "usd", "eur", "gbp", "try", "$", "€", "£"],
    "specifications": ["spec", "specs", "specification", "teknik", "özellik", "dimensions", "weight", "memory", "cpu"],
    "warranty_shipping": ["warranty", "garanti", "shipping", "teslimat", "delivery", "return", "iade"],
    "services": ["service", "services", "hizmet", "hizmetler", "solutions", "products", "scope", "kapsam"],
    "contact": ["contact", "iletişim", "iletisim", "email", "phone", "address", "headquarters"],
    "limits": ["limit", "limits", "quota", "maximum", "timeout", "size"],
    "syllabus_prerequisites": ["syllabus", "prerequisites", "instructor", "topics", "course", "ders", "level"],
}


def infer_facets_from_query(query: str, explicit_facets: list[str] | None = None) -> list[str]:
    """Infer required information facets from explicit list or multi-question user prompt."""
    if explicit_facets:
        return [f.strip() for f in explicit_facets if f.strip()]

    ql = query.lower()
    facets: list[str] = []
    for facet_name, hints in FACET_HINTS.items():
        if any(h in ql for h in hints):
            facets.append(facet_name)

    if facets:
        return facets

    # Fallback: split multi-question prompts on '?' or ';'
    parts = [p.strip() for p in re.split(r"[?;•\n]+", query) if len(p.strip()) >= 8]
    if len(parts) > 1:
        return parts[:6]
    return [query.strip()]


def evaluate_completeness(
    required_facets: list[str],
    context_text: str,
    followup_urls_tried: list[str] | None = None,
) -> CompletenessReport:
    """Check whether every required facet has grounded evidence in the extracted context."""
    text_l = context_text.lower()
    statuses: list[FacetStatus] = []
    missing: list[str] = []

    for facet in required_facets:
        hints = FACET_HINTS.get(facet, [])
        terms = set(hints) | set(expand_query_terms(facet))
        # Keep only informative terms >= 3 chars or currency symbols
        terms = {t for t in terms if len(t) >= 3 or t in ("$", "€", "£", "₺", "hp", "kw", "nm")}

        matched = [t for t in sorted(terms) if t in text_l]
        # Require either >= 2 distinct synonym matches, OR 1 exact facet term near a value/sentence
        found = len(matched) >= 2 or (
            len(matched) == 1 and any(tok in text_l for tok in tokenize_terms(facet))
        )

        preview = ""
        if matched:
            for line in context_text.splitlines():
                if any(m in line.lower() for m in matched[:3]) and len(line.strip()) > 12:
                    preview = line.strip()[:160]
                    break

        statuses.append(
            FacetStatus(
                facet=facet,
                found=found,
                matched_terms=matched[:6],
                evidence_preview=preview,
            )
        )
        if not found:
            missing.append(facet)

    cov = round((len(required_facets) - len(missing)) / max(len(required_facets), 1), 3)
    return CompletenessReport(
        required_facets=required_facets,
        facet_statuses=statuses,
        coverage_ratio=cov,
        missing_facets=missing,
        followup_urls_tried=list(followup_urls_tried or []),
        is_complete=len(missing) == 0,
    )


def select_followup_urls(
    missing_facets: list[str],
    extracted_pages: list[ExtractedContent],
    discovery: DiscoveryProfile,
    already_fetched: set[str],
    max_urls: int = 2,
) -> list[str]:
    """Rank same-domain sub-pages (from links + llms.txt + sitemap) most likely to fill missing facets."""
    if not missing_facets:
        return []

    target_netloc = urlparse(discovery.target_url).netloc
    missing_terms: set[str] = set()
    for f in missing_facets:
        missing_terms.update(FACET_HINTS.get(f, []))
        missing_terms.update(expand_query_terms(f))
    missing_terms = {t for t in missing_terms if len(t) >= 3}

    scored: dict[str, tuple[int, str]] = {}

    def consider(url: str, label: str, bonus: int = 0) -> None:
        if not url or url in already_fetched:
            return
        p = urlparse(url)
        if p.scheme not in ("http", "https"):
            return
        # Stay on same domain/root to avoid drifting off-site or into binary CDN/asset hosts
        base_domain = target_netloc.removeprefix("www.")
        if p.netloc != target_netloc and p.netloc != base_domain and not p.netloc.endswith("." + base_domain):
            return
        if any(p.netloc.lower().startswith(pref) for pref in ("assets.", "cdn.", "static.", "media.", "files.", "download.")):
            return
        if any(
            p.path.lower().endswith(ext)
            for ext in (".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".mp4", ".zip", ".css", ".js", ".pdf", ".doc", ".docx", ".xls", ".xlsx")
        ):
            return
        blob = f"{p.path} {label}".lower()
        term_hits = sum(1 for t in missing_terms if t in blob)
        # Require at least 2 distinct missing-facet keyword matches in URL/anchor so unrelated links aren't crawled
        if term_hits < 2 and not any(k in p.path.lower() for k in ("spec", "ozellik", "pricing", "warranty", "shipping", "return", "contact")):
            return
        score = bonus + term_hits * 3
        if score >= 5:
            prev = scored.get(url)
            if not prev or score > prev[0]:
                scored[url] = (score, label)

    # 1. llms.txt links (highest signal!)
    for item in discovery.llms_txt_links:
        consider(item.get("url", ""), f"{item.get('title', '')} {item.get('description', '')}", bonus=4)

    # 2. In-page links discovered on already-fetched pages
    for page in extracted_pages:
        for lnk in page.links:
            consider(lnk.get("url", ""), lnk.get("text", ""), bonus=2)

    # 3. Sitemap candidate URLs
    for sm_u in discovery.candidate_urls:
        consider(sm_u, "", bonus=1)

    ranked = sorted(scored.items(), key=lambda kv: kv[1][0], reverse=True)
    return [u for u, _ in ranked[:max_urls]]
