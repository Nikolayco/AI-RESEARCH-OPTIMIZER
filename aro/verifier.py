"""Source Verification engine: provenance, dates, and verbatim evidence quotes (Component F)."""

from __future__ import annotations

import re

from aro.models import EvidenceItem, ExtractedContent, SectionChunk


def _best_quote(text: str, query_terms: list[str], max_len: int = 240) -> str:
    """Pick the most informative verbatim line/sentence matching query terms."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return ""

    best_line = lines[0]
    best_score = -1
    for ln in lines:
        ll = ln.lower()
        score = sum(2 for t in query_terms if t in ll)
        if re.search(r"\d", ln):
            score += 1
        if len(ln) < 15:
            score -= 2
        if score > best_score:
            best_score = score
            best_line = ln

    if len(best_line) > max_len:
        return best_line[: max_len - 3].rstrip() + "..."
    return best_line


def build_evidence_items(
    selected_sections: list[SectionChunk],
    extracted_by_url: dict[str, ExtractedContent],
    query_terms: list[str],
    max_items: int = 12,
) -> list[EvidenceItem]:
    """Attach verifiable provenance (URL, dates, extraction method, verbatim quote) to kept sections."""
    items: list[EvidenceItem] = []
    seen_quotes: set[str] = set()

    for sec in selected_sections:
        base_url = sec.source_url.split("#")[0]
        ext = extracted_by_url.get(base_url) or extracted_by_url.get(sec.source_url)
        quote = _best_quote(sec.content, query_terms)
        if not quote or quote in seen_quotes:
            continue
        seen_quotes.add(quote)
        items.append(
            EvidenceItem(
                claim_topic=sec.heading,
                source_url=sec.source_url,
                content_date=ext.published_date if ext else None,
                modified_date=ext.modified_date if ext else None,
                accessed_at=ext.accessed_at if ext else "",
                extraction_method=ext.extraction_method if ext else sec.kind,
                quote=quote,
            )
        )
        if len(items) >= max_items:
            break
    return items
