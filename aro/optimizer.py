"""Context Optimizer: deduplication, query-aware ranking, conflict & uncertainty
preservation, and strict token-budget packing (Component E)."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

from aro.models import (
    ConflictNotice,
    ExtractedContent,
    OptimizedContext,
    SectionChunk,
)
from aro.telemetry import count_tokens
from aro.verifier import build_evidence_items

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "what", "which",
    "who", "how", "when", "where", "does", "have", "has", "can", "about", "into", "your", "their",
    "our", "its", "more", "most", "also", "than", "then", "they", "them", "been", "being",
    "nedir", "nelerdir", "nasil", "nasıl", "için", "icin", "olan", "bir", "veya", "ile", "gibi",
    "daha", "kadar", "hangi", "bilgileri", "bilgisi", "ozellikleri", "özellikleri", "var", "mı", "mi",
}

BOILERPLATE_LINE_RE = re.compile(
    r"^(accept all cookies|cookie settings|privacy policy|terms of service|all rights reserved|"
    r"subscribe to our newsletter|follow us on|skip to (main )?content|sign in|log in|"
    r"back to top|share this|print this page|copyright ©)",
    re.IGNORECASE,
)

# Bilingual semantic expansion helps match Turkish queries against English sites and vice versa
SYNONYM_GROUPS: list[set[str]] = [
    {"engine", "motor", "powertrain", "horse", "hp", "kw", "ps", "tce", "hybrid", "e-tech", "cylinder", "torque", "nm"},
    {"transmission", "gearbox", "şanzıman", "sanziman", "automatic", "manual", "speed", "cvt", "dct", "clutch"},
    {"fuel", "yakıt", "yakit", "consumption", "tüketim", "tuketim", "mpg", "wlTP", "wltp", "l/100", "co2", "emissions", "range"},
    {"boot", "trunk", "bagaj", "luggage", "cargo", "volume", "hacmi", "litres", "liters", "capacity"},
    {"price", "fiyat", "cost", "usd", "eur", "gbp", "try", "pricing", "fee", "rate", "plan", "month", "tier"},
    {"warranty", "garanti", "return", "iade", "shipping", "teslimat", "delivery", "support", "refund"},
    {"specs", "specification", "specifications", "teknik", "özellik", "dimensions", "weight", "size", "cpu", "ram", "memory", "storage", "battery", "display"},
    {"contact", "iletişim", "iletisim", "email", "phone", "address", "headquarters", "office", "hq", "support"},
    {"service", "services", "hizmet", "hizmetler", "products", "solutions", "offerings", "scope", "kapsam"},
    {"limit", "limits", "quota", "maximum", "max", "timeout", "memory", "size", "rate"},
    {"course", "ders", "syllabus", "instructor", "professor", "prerequisites", "topics", "credit", "level"},
    {"author", "authors", "method", "benchmark", "dataset", "result", "accuracy", "abstract", "conclusion"},
]

UNCERTAINTY_RE = re.compile(
    r"\b(subject to change|may vary|varies by|depends on|up to|approximately|approx\.|estimated|"
    r"starting from|from \$|from €|from £|provisional|preliminary|not specified|tbd|beta|deprecated)\b",
    re.IGNORECASE,
)

PRICE_VALUE_RE = re.compile(
    r"(?:USD|EUR|GBP|TRY|\$|€|£|₺)\s?\d[\d.,]*(?:\s?(?:billion|million|trillion|bn|mn|b|m)\b)?",
    re.IGNORECASE,
)

CORPORATE_FINANCE_RE = re.compile(
    r"\b(revenue|order intake|orders|net income|profit|ebitda?|free cash flow|cash flow|"
    r"market cap|valuation|funding|earnings|dividend|sales|fiscal|quarter|q[1-4]\s*fy|fy\s*\d{2,4}|"
    r"billion|million|trillion)\b",
    re.IGNORECASE,
)

LARGE_SCALE_CURRENCY_RE = re.compile(r"(?:billion|million|trillion|bn|mn|\d[bm])$", re.IGNORECASE)


def tokenize_terms(text: str) -> list[str]:
    raw = re.findall(r"[a-zA-Z0-9çğıöşüÇĞİÖŞÜ\-\./]{2,}", text.lower())
    return [t for t in raw if t not in STOPWORDS]


def split_subquestions(query: str) -> list[str]:
    """Split a multi-question query into distinct sub-questions for balanced section packing."""
    q = query.strip()
    if not q:
        return []
    # Split on explicit '?' boundaries or numbered/newline/semicolon boundaries
    if "?" in q:
        parts = [p.strip() + "?" for p in q.split("?") if len(p.strip()) >= 8]
    elif re.search(r"(?:^|\s)\d+[.)]\s+", q):
        parts = [p.strip() for p in re.split(r"(?:^|\s)\d+[.)]\s+", q) if len(p.strip()) >= 8]
    elif "\n" in q or ";" in q:
        parts = [p.strip() for p in re.split(r"[\n;]+", q) if len(p.strip()) >= 8]
    else:
        return [q]
    deduped = list(dict.fromkeys(parts))
    return deduped if len(deduped) >= 2 else [q]


def expand_query_terms(query: str, required_facets: list[str] | None = None) -> list[str]:
    base = tokenize_terms(query)
    if required_facets:
        for f in required_facets:
            base.extend(tokenize_terms(f))
    expanded = set(base)
    for term in list(expanded):
        for group in SYNONYM_GROUPS:
            if term in group or any(term in g or g in term for g in group if len(term) >= 4 and len(g) >= 4):
                expanded.update(w.lower() for w in group)
    return sorted(expanded)


def _strip_boilerplate_lines(text: str) -> str:
    kept: list[str] = []
    seen_lines: set[str] = set()
    for line in text.splitlines():
        s = line.strip()
        if not s:
            if kept and kept[-1] != "":
                kept.append("")
            continue
        if BOILERPLATE_LINE_RE.match(s):
            continue
        norm = re.sub(r"\s+", " ", s.lower())
        # Deduplicate exact repeated non-table lines inside a single block
        if not s.startswith("|") and len(norm) > 25 and norm in seen_lines:
            continue
        seen_lines.add(norm)
        kept.append(line)
    return "\n".join(kept).strip()


def _shingle_signature(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9çğıöşü]{3,}", text.lower())
    if len(words) < 5:
        return set(words)
    return {" ".join(words[i : i + 4]) for i in range(0, min(len(words) - 3, 80))}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def detect_conflicts(sections: list[SectionChunk]) -> list[ConflictNotice]:
    """Detect conflicting numeric/pricing values across sections or sources instead of hiding them.

    Excludes corporate financial statement metrics (e.g., revenue, order intake, net income,
    billion/million-scale figures) so distinct financial KPIs are not mislabeled as product price conflicts.
    """
    conflicts: list[ConflictNotice] = []
    price_sources: dict[str, set[str]] = {}
    for sec in sections:
        heading_is_corporate = bool(CORPORATE_FINANCE_RE.search(sec.heading))
        for line in sec.content.splitlines():
            if heading_is_corporate or CORPORATE_FINANCE_RE.search(line):
                continue
            for m in PRICE_VALUE_RE.findall(line):
                cleaned_m = m.strip().rstrip(".,")
                if LARGE_SCALE_CURRENCY_RE.search(cleaned_m):
                    continue
                norm = re.sub(r"\s+", " ", cleaned_m.upper())
                price_sources.setdefault(norm, set()).add(sec.source_url)

    # If multiple distinct prices appear across different sources or alongside structured data, note them transparently
    if len(price_sources) >= 2:
        vals = sorted(price_sources.keys())[:6]
        srcs = sorted({s for ss in price_sources.values() for s in ss})[:4]
        conflicts.append(
            ConflictNotice(
                topic="Multiple price figures observed",
                values=vals,
                sources=srcs,
                note="Multiple price values appear (may reflect trims, variants, plans, currency, or regional differences). Verify which tier applies.",
            )
        )
    return conflicts


def detect_uncertainties(sections: list[SectionChunk]) -> list[str]:
    notes: list[str] = []
    seen: set[str] = set()
    for sec in sections:
        for line in sec.content.splitlines():
            s = line.strip()
            if 20 <= len(s) <= 220 and UNCERTAINTY_RE.search(s):
                key = s[:80].lower()
                if key not in seen:
                    seen.add(key)
                    notes.append(f"{s} ({sec.source_url})")
                    if len(notes) >= 5:
                        return notes
    return notes


class ContextOptimizer:
    """Packs the highest-value, deduplicated, provenance-backed evidence within a token budget."""

    def __init__(self, max_tokens: int = 2800) -> None:
        self.max_tokens = max_tokens

    def optimize(
        self,
        query: str,
        extracted_pages: list[ExtractedContent],
        required_facets: list[str] | None = None,
        max_tokens: int | None = None,
    ) -> OptimizedContext:
        budget = max_tokens or self.max_tokens
        core_terms = tokenize_terms(query)
        if required_facets:
            for f in required_facets:
                core_terms.extend(tokenize_terms(f))
        core_set = set(core_terms)
        expanded_terms = expand_query_terms(query, required_facets)
        expanded_set = set(expanded_terms)

        raw_token_est = sum(p.raw_token_estimate for p in extracted_pages)
        extracted_by_url = {p.final_url: p for p in extracted_pages}
        for p in extracted_pages:
            extracted_by_url[p.url] = p

        # 1. Clean & deduplicate candidate sections across all fetched pages
        candidates: list[SectionChunk] = []
        seen_hashes: set[str] = set()
        seen_sigs: list[set[str]] = []
        deduped = 0

        for page in extracted_pages:
            for sec in page.sections:
                cleaned = _strip_boilerplate_lines(sec.content)
                if not cleaned:
                    continue
                # Preserve short KPI stat cards when the heading itself carries substantive/numeric context
                is_kpi_card = len(sec.heading) >= 12 and (
                    bool(re.search(r"\d", sec.heading)) or (len(sec.heading) + len(cleaned) >= 30)
                )
                if len(cleaned) < 20 and not is_kpi_card:
                    continue
                dedup_text = f"{sec.heading}\n{cleaned}" if len(cleaned) < 40 else cleaned
                h = hashlib.sha256(dedup_text.lower().encode("utf-8")).hexdigest()
                if h in seen_hashes:
                    deduped += 1
                    continue
                sig = _shingle_signature(dedup_text)
                if sig and any(_jaccard(sig, prev) >= 0.78 for prev in seen_sigs):
                    deduped += 1
                    continue
                seen_hashes.add(h)
                seen_sigs.append(sig)
                candidates.append(
                    SectionChunk(
                        heading=sec.heading,
                        content=cleaned,
                        kind=sec.kind,
                        source_url=sec.source_url or page.final_url,
                        token_estimate=count_tokens(cleaned),
                        is_changed=sec.is_changed,
                    )
                )

        if not candidates:
            empty_md = f"# Research Context\n\nNo extractable content found for query: {query}\n"
            return OptimizedContext(
                query=query,
                markdown=empty_md,
                token_estimate=count_tokens(empty_md),
                raw_token_estimate=raw_token_est,
                reduction_pct=0.0,
                kept_sections=0,
                dropped_sections=0,
                deduped_blocks=deduped,
                uncertainties=["No extractable text/structured content was returned by target source(s)."],
                sources=[p.final_url for p in extracted_pages],
            )

        # 2. BM25-inspired + structural scoring (query relevance + facet coverage + table/JSON-LD boost)
        n_docs = len(candidates)
        doc_tokens = [Counter(tokenize_terms(f"{c.heading} {c.content}")) for c in candidates]
        avg_dl = sum(sum(dt.values()) for dt in doc_tokens) / max(n_docs, 1)

        df: Counter[str] = Counter()
        for dt in doc_tokens:
            for term in dt:
                df[term] += 1

        for idx, (sec, tf) in enumerate(zip(candidates, doc_tokens)):
            dl = sum(tf.values()) or 1
            bm25 = 0.0
            for term in expanded_set:
                f = tf.get(term, 0)
                if f == 0:
                    continue
                idf = math.log(1.0 + (n_docs - df.get(term, 0) + 0.5) / (df.get(term, 0) + 0.5))
                weight = 2.0 if term in core_set else 1.0
                bm25 += weight * idf * ((f * 2.2) / (f + 1.2 * (1.0 - 0.75 + 0.75 * (dl / max(avg_dl, 1.0)))))

            # Structural boosts so key tables, JSON-LD specs, and intro/abstract are never accidentally dropped
            boost = 0.0
            if sec.kind == "structured_data":
                boost += 3.5
            elif sec.kind == "table":
                boost += 2.5
            elif sec.kind == "pdf_page" and sec.heading.startswith("PDF Page 1/"):
                boost += 6.0  # Always anchor Title + Abstract on multi-page PDFs
            elif idx == 0:
                boost += 1.5
            if sec.is_changed:
                boost += 2.0
            # Slight density boost for numeric/factual blocks when query asks for specs/prices/limits
            if re.search(r"\d", sec.content):
                boost += 0.6

            # Heading match bonus
            heading_l = sec.heading.lower()
            if any(t in heading_l for t in core_set):
                boost += 2.5

            sec.score = round(bm25 + boost, 4)

        # 3. Greedy diverse selection under token budget (ensuring every facet gets represented if present)
        ranked = sorted(candidates, key=lambda s: s.score, reverse=True)
        selected: list[SectionChunk] = []
        used_tokens = 250  # reserve tokens for metadata header & source verification footer
        selected_ids: set[int] = set()

        # First pass: guarantee at least one top-scoring section per required facet if any matches
        if required_facets:
            for facet in required_facets:
                f_terms = set(expand_query_terms(facet))
                for i, sec in enumerate(ranked):
                    if i in selected_ids:
                        continue
                    blob = f"{sec.heading} {sec.content}".lower()
                    if any(t in blob for t in f_terms):
                        if used_tokens + sec.token_estimate <= budget or not selected:
                            selected.append(sec)
                            selected_ids.add(i)
                            used_tokens += sec.token_estimate + 15
                        break

        # Balanced multi-question pass: ensure every sub-question gets dedicated evidence coverage
        subquestions = split_subquestions(query)
        if len(subquestions) >= 2:
            for sq in subquestions:
                sq_core = set(tokenize_terms(sq))
                sq_exp = set(expand_query_terms(sq))
                if not sq_exp:
                    continue
                best_idx = -1
                best_sq_score = 0.0
                for i, sec in enumerate(ranked):
                    if i in selected_ids:
                        continue
                    if used_tokens + sec.token_estimate > budget and selected:
                        continue
                    blob_terms = set(tokenize_terms(f"{sec.heading} {sec.content}"))
                    core_hits = len(sq_core & blob_terms)
                    exp_hits = len(sq_exp & blob_terms)
                    if core_hits == 0 and exp_hits == 0:
                        continue
                    sq_score = core_hits * 3.0 + exp_hits * 0.8 + min(sec.score, 10.0) * 0.25
                    if sq_score > best_sq_score:
                        best_sq_score = sq_score
                        best_idx = i
                if best_idx >= 0:
                    sec = ranked[best_idx]
                    selected.append(sec)
                    selected_ids.add(best_idx)
                    used_tokens += sec.token_estimate + 15

        # Second pass: fill remaining budget by highest relevance score
        for i, sec in enumerate(ranked):
            if i in selected_ids:
                continue
            if used_tokens + sec.token_estimate <= budget:
                selected.append(sec)
                selected_ids.add(i)
                used_tokens += sec.token_estimate + 15
            elif used_tokens < budget - 160 and sec.score >= 3.0:
                # Truncate a high-value oversized section cleanly to fit remaining budget
                avail_chars = max(300, (budget - used_tokens - 40) * 3)
                clipped = sec.content[:avail_chars].rsplit("\n", 1)[0] + "\n*(section clipped to token budget)*"
                clipped_sec = SectionChunk(
                    heading=sec.heading,
                    content=clipped,
                    kind=sec.kind,
                    source_url=sec.source_url,
                    score=sec.score,
                    token_estimate=count_tokens(clipped),
                    is_changed=sec.is_changed,
                )
                selected.append(clipped_sec)
                selected_ids.add(i)
                used_tokens += clipped_sec.token_estimate + 15
                break

        # Preserve original document order among selected sections for readability
        order_map = {id(s): idx for idx, s in enumerate(candidates)}
        selected.sort(key=lambda s: order_map.get(id(s), 9999))

        conflicts = detect_conflicts(selected)
        uncertainties = detect_uncertainties(selected)
        evidence = build_evidence_items(selected, extracted_by_url, list(core_set) or expanded_terms[:10])

        # 4. Assemble compact Markdown payload
        md_parts: list[str] = []
        sources_list = list(dict.fromkeys(p.final_url for p in extracted_pages))
        md_parts.append(f"# Optimized Research Context\n**Query:** {query}")

        # Compact source metadata table
        md_parts.append("\n## Sources & Provenance")
        for p in extracted_pages:
            meta_bits = [f"URL: {p.final_url}", f"Method: {p.extraction_method}", f"Accessed: {p.accessed_at}"]
            if p.title:
                meta_bits.insert(0, f"Title: {p.title}")
            if p.published_date:
                meta_bits.append(f"Published: {p.published_date}")
            if p.modified_date:
                meta_bits.append(f"Updated: {p.modified_date}")
            md_parts.append("- " + " | ".join(meta_bits))

        md_parts.append("\n## Extracted Relevant Content")
        for sec in selected:
            tag = " *(UPDATED)*" if sec.is_changed else ""
            md_parts.append(f"\n### {sec.heading}{tag}\n*Source: {sec.source_url}*\n\n{sec.content}")

        if conflicts:
            md_parts.append("\n## Potential Conflicts / Variants Observed")
            for c in conflicts:
                md_parts.append(f"- **{c.topic}**: {', '.join(c.values)} — {c.note}")

        if uncertainties:
            md_parts.append("\n## Caveats & Uncertainties")
            for u in uncertainties:
                md_parts.append(f"- {u}")

        if evidence:
            md_parts.append("\n## Verifiable Evidence Quotes")
            for ev in evidence[:8]:
                dt_info = f" (content date: {ev.content_date})" if ev.content_date else ""
                md_parts.append(f'- [{ev.claim_topic}]({ev.source_url}){dt_info}: "{ev.quote}"')

        final_md = "\n".join(md_parts).strip() + "\n"
        opt_tokens = count_tokens(final_md)
        reduction_pct = (
            round(max(0.0, (1.0 - opt_tokens / raw_token_est) * 100.0), 2)
            if raw_token_est > 0
            else 0.0
        )

        return OptimizedContext(
            query=query,
            markdown=final_md,
            token_estimate=opt_tokens,
            raw_token_estimate=raw_token_est,
            reduction_pct=reduction_pct,
            kept_sections=len(selected),
            dropped_sections=max(0, len(candidates) - len(selected)),
            deduped_blocks=deduped,
            conflicts=conflicts,
            uncertainties=uncertainties,
            evidence=evidence,
            sources=sources_list,
        )
