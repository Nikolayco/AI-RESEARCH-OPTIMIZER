"""Intelligent multi-format content extraction (Component C).

Supports:
- Clean main-content text (Markdown, HTML via Trafilatura + BeautifulSoup)
- Tables preserved cleanly as Markdown tables
- Product info, technical specifications, and prices (JSON-LD, tables, <dl>, key-value blocks)
- PDFs with per-page chunking for selective retrieval
- Image metadata (alt, caption, src) without downloading binary images
- Links preserved with anchor text and resolved absolute URLs
- Video subtitles / captions (<track>, WebVTT/SRT, VideoObject transcripts)
- Structured data (JSON-LD, Schema.org, OpenGraph, publication/modification dates)
"""

from __future__ import annotations

import io
import json
import re
from typing import Any
from urllib.parse import urljoin

import trafilatura
from bs4 import BeautifulSoup, Tag
from pypdf import PdfReader

from aro.models import ExtractedContent, FetchResult, SectionChunk
from aro.telemetry import count_tokens

NOISE_TAGS = {"script", "style", "noscript", "svg", "canvas", "iframe", "template", "form", "button"}
NOISE_ROLES = {"navigation", "banner", "contentinfo", "complementary", "search", "dialog"}
NOISE_CLASS_RE = re.compile(
    r"(cookie|consent|popup|modal|advert|ad-slot|sponsor|newsletter|subscribe|social-share|"
    r"breadcrumb|footer|menu-toggle|skip-link|promo-banner)",
    re.IGNORECASE,
)
PRESERVE_CLASS_RE = re.compile(
    r"(course-info|product-info|spec|pricing|detail|summary|metadata|fact|feature|overview)",
    re.IGNORECASE,
)

PRICE_RE = re.compile(
    r"(?:(?:US|CA|AU)?\$|€|£|₺|TL|USD|EUR|GBP|TRY)\s?\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})?"
    r"|\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})?\s?(?:TL|TRY|USD|EUR|GBP|€|£|\$|₺)",
    re.IGNORECASE,
)

SPEC_VALUE_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s?(?:kW|hp|PS|bhp|Nm|cc|cm3|L|l|litres|liters|mpg|l/100\s?km|g/km|"
    r"km/h|mph|mm|cm|m|kg|g|lbs|GB|TB|MB|KB|GHz|MHz|W|mAh|Wh|V|ms|s|Hz|px|MP|inch|\"|cores|threads)\b",
    re.IGNORECASE,
)


def _clean_ws(text: str) -> str:
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", text)).strip()


def _extract_json_ld(soup: BeautifulSoup) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for tag in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = (tag.string or tag.get_text() or "").strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            # Try cleaning trailing commas/control chars
            try:
                cleaned = re.sub(r"[\x00-\x1f]+", " ", raw)
                parsed = json.loads(cleaned)
            except Exception:
                continue
        if isinstance(parsed, list):
            items.extend(x for x in parsed if isinstance(x, dict))
        elif isinstance(parsed, dict):
            if "@graph" in parsed and isinstance(parsed["@graph"], list):
                items.extend(x for x in parsed["@graph"] if isinstance(x, dict))
            else:
                items.append(parsed)
    return items


def _summarize_json_ld(items: list[dict[str, Any]]) -> tuple[str, dict[str, str], list[str], str | None, str | None, list[str]]:
    """Distill useful fields from JSON-LD without dumping giant boilerplate graphs."""
    lines: list[str] = []
    specs: dict[str, str] = {}
    prices: list[str] = []
    pub_date: str | None = None
    mod_date: str | None = None
    video_captions: list[str] = []

    interesting_types = {
        "Product", "Offer", "AggregateOffer", "Car", "Vehicle", "MotorizedBicycle",
        "Article", "NewsArticle", "BlogPosting", "TechArticle", "WebPage",
        "Organization", "Corporation", "LocalBusiness", "Course", "CourseInstance",
        "FAQPage", "SoftwareApplication", "Service", "VideoObject",
    }

    for item in items:
        raw_type = item.get("@type", "")
        types = raw_type if isinstance(raw_type, list) else [raw_type]
        type_str = ", ".join(str(t) for t in types if t)

        if not pub_date and item.get("datePublished"):
            pub_date = str(item["datePublished"])
        if not mod_date and item.get("dateModified"):
            mod_date = str(item["dateModified"])

        if item.get("transcript"):
            video_captions.append(str(item["transcript"])[:1500])

        if not any(t in interesting_types for t in types):
            continue

        name = item.get("name") or item.get("headline")
        desc = item.get("description")
        if name:
            lines.append(f"- **[{type_str}] {name}**")
        if desc and isinstance(desc, str):
            lines.append(f"  - Description: {_clean_ws(desc)[:400]}")

        # Extract offers / pricing
        offers = item.get("offers")
        if isinstance(offers, dict):
            offers = [offers]
        if isinstance(offers, list):
            for off in offers[:8]:
                if not isinstance(off, dict):
                    continue
                cur = off.get("priceCurrency", "")
                p = off.get("price") or off.get("lowPrice")
                high = off.get("highPrice")
                avail = str(off.get("availability", "")).split("/")[-1]
                if p is not None:
                    p_str = f"{cur} {p}" + (f" - {high}" if high else "")
                    prices.append(p_str.strip())
                    lines.append(f"  - Price: {p_str.strip()}" + (f" ({avail})" if avail else ""))
                # Shipping / warranty details
                for k in ("shippingDetails", "hasMerchantReturnPolicy", "warranty"):
                    if off.get(k):
                        lines.append(f"  - {k}: {json.dumps(off[k], ensure_ascii=False)[:250]}")

        # Vehicle / Product / Organization / Course specific fields
        for field_key in (
            "brand", "sku", "mpn", "model", "fuelType", "vehicleEngine", "vehicleTransmission",
            "fuelConsumption", "cargoVolume", "driveWheelConfiguration", "seatingCapacity",
            "telephone", "email", "address", "contactPoint", "provider", "courseCode",
            "educationalLevel", "timeRequired", "author", "publisher", "warranty", "weight",
            "width", "height", "depth", "material", "color",
        ):
            val = item.get(field_key)
            if val is None:
                continue
            if isinstance(val, dict):
                val_str = val.get("name") or val.get("value") or json.dumps(val, ensure_ascii=False)[:200]
            elif isinstance(val, list):
                parts = []
                for v in val[:6]:
                    if isinstance(v, dict):
                        parts.append(str(v.get("name") or v.get("value") or json.dumps(v, ensure_ascii=False)[:120]))
                    else:
                        parts.append(str(v))
                val_str = "; ".join(parts)
            else:
                val_str = str(val)
            val_str = _clean_ws(val_str)
            if val_str:
                specs[field_key] = val_str
                lines.append(f"  - {field_key}: {val_str}")

        # additionalProperty (very common in e-commerce & automotive specs!)
        add_props = item.get("additionalProperty")
        if isinstance(add_props, list):
            for prop in add_props[:30]:
                if isinstance(prop, dict) and prop.get("name") and prop.get("value") is not None:
                    k = str(prop["name"]).strip()
                    v = str(prop["value"]).strip()
                    unit = str(prop.get("unitText") or prop.get("unitCode") or "").strip()
                    full_v = f"{v} {unit}".strip()
                    specs[k] = full_v
                    lines.append(f"  - {k}: {full_v}")

        # FAQPage
        if "FAQPage" in types and isinstance(item.get("mainEntity"), list):
            for q in item["mainEntity"][:10]:
                if isinstance(q, dict):
                    q_text = q.get("name", "")
                    a_obj = q.get("acceptedAnswer", {})
                    a_text = a_obj.get("text", "") if isinstance(a_obj, dict) else ""
                    if q_text and a_text:
                        lines.append(f"  - Q: {_clean_ws(str(q_text))} | A: {_clean_ws(str(a_text))[:300]}")

    return "\n".join(lines), specs, prices, pub_date, mod_date, video_captions


def _html_table_to_markdown(table: Tag) -> str:
    """Convert an HTML <table> cleanly into a compact Markdown table."""
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = [
            _clean_ws(c.get_text(" ", strip=True)).replace("|", "\\|")
            for c in tr.find_all(["th", "td"])
        ]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ""

    max_cols = max(len(r) for r in rows)
    if max_cols == 0 or len(rows) < 2:
        return ""
    # Skip layout tables with 1 huge cell
    if max_cols == 1 and len(rows) <= 2:
        return ""

    norm_rows = [r + [""] * (max_cols - len(r)) for r in rows[:60]]
    header = norm_rows[0]
    md_lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * max_cols) + " |",
    ]
    for r in norm_rows[1:]:
        md_lines.append("| " + " | ".join(r) + " |")
    if len(rows) > 60:
        md_lines.append(f"*(table truncated: showing 60 of {len(rows)} rows)*")
    return "\n".join(md_lines)


def _extract_dl_specs(soup: BeautifulSoup) -> dict[str, str]:
    specs: dict[str, str] = {}
    for dl in soup.find_all("dl"):
        dts = dl.find_all("dt")
        dds = dl.find_all("dd")
        for dt, dd in zip(dts, dds):
            k = _clean_ws(dt.get_text(" ", strip=True))
            v = _clean_ws(dd.get_text(" ", strip=True))
            if k and v and len(k) < 120 and len(v) < 400:
                specs[k] = v
    return specs


def _extract_meta_dates(soup: BeautifulSoup) -> tuple[str | None, str | None]:
    pub, mod = None, None
    pub_keys = ("article:published_time", "og:published_time", "pubdate", "date", "dc.date", "publish-date")
    mod_keys = ("article:modified_time", "og:updated_time", "last-modified", "modified", "dc.date.modified")
    for meta in soup.find_all("meta"):
        key = (meta.get("property") or meta.get("name") or "").lower().strip()
        val = (meta.get("content") or "").strip()
        if not val:
            continue
        if not pub and key in pub_keys:
            pub = val
        if not mod and key in mod_keys:
            mod = val
    if not pub:
        time_tag = soup.find("time")
        if time_tag:
            pub = (time_tag.get("datetime") or time_tag.get_text(strip=True) or "").strip() or None
    return pub, mod


def _split_markdown_into_sections(md_text: str, source_url: str, kind: str = "text") -> list[SectionChunk]:
    """Split Markdown document into heading-aware sections for fine-grained context selection."""
    sections: list[SectionChunk] = []
    current_heading = "Overview"
    current_lines: list[str] = []

    def flush() -> None:
        body = _clean_ws("\n".join(current_lines))
        if body:
            # Break very long single sections into ~2000 char chunks so pruning stays granular
            if len(body) > 2500:
                paras = [p.strip() for p in re.split(r"\n{2,}", body) if p.strip()]
                buf: list[str] = []
                buf_len = 0
                part = 1
                for p in paras:
                    if buf and buf_len + len(p) > 2200:
                        txt = "\n\n".join(buf)
                        sections.append(
                            SectionChunk(
                                heading=f"{current_heading} (part {part})",
                                content=txt,
                                kind=kind,
                                source_url=source_url,
                                token_estimate=count_tokens(txt),
                            )
                        )
                        buf = [p]
                        buf_len = len(p)
                        part += 1
                    else:
                        buf.append(p)
                        buf_len += len(p)
                if buf:
                    txt = "\n\n".join(buf)
                    h = current_heading if part == 1 else f"{current_heading} (part {part})"
                    sections.append(
                        SectionChunk(
                            heading=h,
                            content=txt,
                            kind=kind,
                            source_url=source_url,
                            token_estimate=count_tokens(txt),
                        )
                    )
            else:
                sections.append(
                    SectionChunk(
                        heading=current_heading,
                        content=body,
                        kind=kind,
                        source_url=source_url,
                        token_estimate=count_tokens(body),
                    )
                )

    for line in md_text.splitlines():
        m = re.match(r"^(#{1,4})\s+(.+)$", line.strip())
        if m:
            flush()
            current_heading = m.group(2).strip()
            current_lines = []
        else:
            current_lines.append(line)
    flush()
    return sections


def parse_vtt_or_srt(caption_text: str) -> str:
    """Clean WebVTT or SRT subtitle text into plain transcript lines."""
    lines: list[str] = []
    for line in caption_text.splitlines():
        s = line.strip()
        if not s or s.upper() == "WEBVTT" or s.isdigit() or "-->" in s:
            continue
        s = re.sub(r"<[^>]+>", "", s)
        if s and (not lines or lines[-1] != s):
            lines.append(s)
    return " ".join(lines)


def extract_pdf_tables(raw_page_text: str, max_tables: int = 4) -> list[str]:
    """Detect column-aligned tabular blocks in layout-extracted PDF page text and convert to Markdown tables."""
    if not raw_page_text:
        return []

    def _split_row(line: str) -> list[str]:
        s = line.strip()
        if not s:
            return []
        if "|" in s and s.count("|") >= 2:
            cells = [c.strip() for c in s.strip("|").split("|") if c.strip()]
            return cells if 2 <= len(cells) <= 10 else []
        cells = [re.sub(r"\s+", " ", c).strip() for c in re.split(r"\s{2,}|\t+", s) if c.strip()]
        if 2 <= len(cells) <= 10 and all(len(c) <= 80 for c in cells):
            return cells
        return []

    def _finalize_block(rows: list[list[str]]) -> str | None:
        if len(rows) < 3:
            return None
        col_counts = [len(r) for r in rows]
        # Require consistent columnar alignment across rows and at least one numeric cell
        target_cols = max(set(col_counts), key=col_counts.count)
        aligned = [r for r in rows if abs(len(r) - target_cols) <= 1]
        if len(aligned) < 3 or target_cols < 2:
            return None
        has_digits = sum(1 for r in aligned[1:] if any(re.search(r"\d", c) for c in r))
        if has_digits == 0:
            return None
        norm_rows = [
            (r + [""] * target_cols)[:target_cols]
            for r in aligned[:25]
        ]
        header = "| " + " | ".join(c.replace("|", "\\|") for c in norm_rows[0]) + " |"
        sep = "| " + " | ".join("---" for _ in range(target_cols)) + " |"
        body = [
            "| " + " | ".join(c.replace("|", "\\|") for c in r) + " |"
            for r in norm_rows[1:]
        ]
        return "\n".join([header, sep, *body])

    tables: list[str] = []
    current_rows: list[list[str]] = []
    for line in raw_page_text.splitlines():
        cells = _split_row(line)
        if cells:
            if current_rows and abs(len(cells) - len(current_rows[-1])) > 2:
                tbl = _finalize_block(current_rows)
                if tbl:
                    tables.append(tbl)
                    if len(tables) >= max_tables:
                        return tables
                current_rows = [cells]
            else:
                current_rows.append(cells)
        else:
            if current_rows:
                tbl = _finalize_block(current_rows)
                if tbl:
                    tables.append(tbl)
                    if len(tables) >= max_tables:
                        return tables
                current_rows = []
    if current_rows and len(tables) < max_tables:
        tbl = _finalize_block(current_rows)
        if tbl:
            tables.append(tbl)
    return tables


class IntelligentExtractor:
    """Multi-format extractor preserving high-value facts while stripping page noise."""

    def extract(self, fetch: FetchResult) -> ExtractedContent:
        fmt = fetch.format_used
        # Preserve underlying content format when served from cache
        if fmt in ("cache_local", "cache_304"):
            ct = (fetch.content_type or "").lower()
            if "pdf" in ct or fetch.body[:5] == b"%PDF-":
                fmt = "pdf"
            elif "markdown" in ct:
                fmt = "markdown_negotiated"
            elif "json" in ct:
                fmt = "json_api"
            elif "rss" in ct or "atom" in ct or ("xml" in ct and b"<rss" in fetch.body[:400]):
                fmt = "rss"
            else:
                fmt = "html"

        if fmt == "pdf":
            return self._extract_pdf(fetch)
        if fmt == "markdown_negotiated" or fmt == "llms_txt" or fmt == "plain_text":
            return self._extract_markdown(fetch, fmt)
        if fmt == "json_api":
            return self._extract_json(fetch)
        if fmt == "rss":
            return self._extract_rss(fetch)
        return self._extract_html(fetch)

    def _extract_markdown(self, fetch: FetchResult, method: str) -> ExtractedContent:
        text = fetch.text
        title = ""
        pub_date = None
        mod_date = fetch.last_modified

        # Parse optional YAML frontmatter (e.g. Cloudflare Markdown for Agents)
        fm_match = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.DOTALL)
        body = text
        desc = ""
        if fm_match:
            fm_text = fm_match.group(1)
            body = text[fm_match.end():]
            for line in fm_text.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    kl = k.strip().lower()
                    vl = v.strip().strip('"').strip("'")
                    if kl == "title" and not title:
                        title = vl
                    elif kl == "description" and not desc:
                        desc = vl
                    elif kl in ("date", "published", "datepublished"):
                        pub_date = vl
                    elif kl in ("updated", "modified", "datemodified"):
                        mod_date = vl

        if not title:
            m = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
            if m:
                title = m.group(1).strip()

        sections = _split_markdown_into_sections(body, fetch.final_url, kind="text")
        if desc and len(desc) >= 20:
            sections.insert(
                0,
                SectionChunk(
                    heading="Document Metadata Summary",
                    content=desc,
                    kind="structured_data",
                    source_url=fetch.final_url,
                    token_estimate=count_tokens(desc),
                ),
            )
        links = [
            {"text": m.group(1).strip(), "url": urljoin(fetch.final_url, m.group(2).strip())}
            for m in re.finditer(r"\[([^\]]{1,120})\]\(([^)\s]+)\)", body)
        ][:100]
        prices = list(dict.fromkeys(PRICE_RE.findall(body)))[:25]
        tables = [m.group(0) for m in re.finditer(r"(?:^\|.+\|\n){3,}", body, re.MULTILINE)]

        return ExtractedContent(
            url=fetch.url,
            final_url=fetch.final_url,
            title=title,
            published_date=pub_date,
            modified_date=mod_date,
            accessed_at=fetch.accessed_at,
            extraction_method=method,
            sections=sections,
            tables=tables,
            prices=prices,
            links=links,
            raw_text_length=len(text),
            raw_token_estimate=count_tokens(text),
        )

    def _extract_json(self, fetch: FetchResult) -> ExtractedContent:
        raw_text = fetch.text
        sections: list[SectionChunk] = []
        specs: dict[str, str] = {}
        prices: list[str] = []
        title = ""
        pub_date = None
        mod_date = fetch.last_modified

        try:
            data = json.loads(raw_text)
        except Exception:
            sections.append(
                SectionChunk(
                    heading="JSON Payload",
                    content=raw_text[:6000],
                    kind="structured_data",
                    source_url=fetch.final_url,
                    token_estimate=count_tokens(raw_text[:6000]),
                )
            )
            return ExtractedContent(
                url=fetch.url,
                final_url=fetch.final_url,
                extraction_method="json_api",
                sections=sections,
                raw_text_length=len(raw_text),
                raw_token_estimate=count_tokens(raw_text),
            )

        # Shopify /products/<handle>.json specialization
        if isinstance(data, dict) and "product" in data and isinstance(data["product"], dict):
            prod = data["product"]
            title = str(prod.get("title", ""))
            pub_date = prod.get("published_at") or prod.get("created_at")
            mod_date = prod.get("updated_at") or mod_date
            body_html = prod.get("body_html") or ""
            body_clean = BeautifulSoup(body_html, "lxml").get_text("\n", strip=True) if body_html else ""

            variants_lines = ["| Variant | Price | SKU | Available |", "| --- | --- | --- | --- |"]
            for v in prod.get("variants", [])[:25]:
                p = v.get("price", "")
                if p:
                    prices.append(f"${p}")
                variants_lines.append(
                    f"| {v.get('title', '')} | {p} | {v.get('sku', '')} | {v.get('available', '')} |"
                )
            variants_md = "\n".join(variants_lines)
            summary = (
                f"Product: {title}\nVendor: {prod.get('vendor', '')}\n"
                f"Type: {prod.get('product_type', '')}\nTags: {prod.get('tags', '')}\n"
            )
            sections.append(
                SectionChunk(
                    heading="Product Summary (JSON API)",
                    content=summary,
                    kind="structured_data",
                    source_url=fetch.final_url,
                    token_estimate=count_tokens(summary),
                )
            )
            sections.append(
                SectionChunk(
                    heading="Variants & Pricing (JSON API)",
                    content=variants_md,
                    kind="table",
                    source_url=fetch.final_url,
                    token_estimate=count_tokens(variants_md),
                )
            )
            if body_clean:
                sections.extend(_split_markdown_into_sections(body_clean, fetch.final_url, kind="text"))
        else:
            pretty = json.dumps(data, indent=2, ensure_ascii=False)
            if isinstance(data, dict):
                title = str(data.get("name") or data.get("title") or data.get("full_name") or "")
            chunks = _split_markdown_into_sections(f"# Structured JSON Data\n\n```json\n{pretty[:12000]}\n```", fetch.final_url, kind="structured_data")
            sections.extend(chunks)

        return ExtractedContent(
            url=fetch.url,
            final_url=fetch.final_url,
            title=title,
            published_date=pub_date,
            modified_date=mod_date,
            accessed_at=fetch.accessed_at,
            extraction_method="json_api",
            sections=sections,
            specs=specs,
            prices=list(dict.fromkeys(prices)),
            raw_text_length=len(raw_text),
            raw_token_estimate=count_tokens(raw_text),
        )

    def _extract_rss(self, fetch: FetchResult) -> ExtractedContent:
        soup = BeautifulSoup(fetch.text, "xml")
        channel_title = ""
        t = soup.find("title")
        if t:
            channel_title = t.get_text(strip=True)

        items = soup.find_all(["item", "entry"])
        sections: list[SectionChunk] = []
        links: list[dict[str, str]] = []
        pub_date = None

        for item in items[:30]:
            it_title = (item.find("title").get_text(strip=True) if item.find("title") else "Untitled")
            link_tag = item.find("link")
            it_link = ""
            if link_tag:
                it_link = (link_tag.get("href") or link_tag.get_text(strip=True) or "").strip()
            dt_tag = item.find(["pubDate", "published", "updated"])
            it_date = dt_tag.get_text(strip=True) if dt_tag else ""
            if not pub_date and it_date:
                pub_date = it_date
            desc_tag = item.find(["description", "summary", "content"])
            it_desc = ""
            if desc_tag:
                it_desc = BeautifulSoup(desc_tag.get_text(), "lxml").get_text(" ", strip=True)
            block = f"**{it_title}** ({it_date})\nURL: {it_link}\n{it_desc[:500]}"
            sections.append(
                SectionChunk(
                    heading=it_title[:100],
                    content=block,
                    kind="text",
                    source_url=it_link or fetch.final_url,
                    token_estimate=count_tokens(block),
                )
            )
            if it_link:
                links.append({"text": it_title, "url": it_link})

        return ExtractedContent(
            url=fetch.url,
            final_url=fetch.final_url,
            title=channel_title,
            published_date=pub_date,
            modified_date=fetch.last_modified,
            accessed_at=fetch.accessed_at,
            extraction_method="rss_atom",
            sections=sections,
            links=links,
            raw_text_length=len(fetch.text),
            raw_token_estimate=count_tokens(fetch.text),
        )

    def _extract_pdf(self, fetch: FetchResult) -> ExtractedContent:
        sections: list[SectionChunk] = []
        tables: list[str] = []
        title = ""
        pub_date = None
        full_text_len = 0

        try:
            reader = PdfReader(io.BytesIO(fetch.body))
            meta = reader.metadata or {}
            title = str(meta.get("/Title") or "").strip()
            pub_date = str(meta.get("/CreationDate") or "").strip() or None
            num_pages = len(reader.pages)

            for idx, page in enumerate(reader.pages, start=1):
                raw_plain = page.extract_text() or ""
                page_text = _clean_ws(raw_plain)
                if not page_text:
                    continue
                full_text_len += len(page_text)
                if not title and idx == 1:
                    first_line = page_text.splitlines()[0].strip()
                    title = first_line[:140]
                sections.append(
                    SectionChunk(
                        heading=f"PDF Page {idx}/{num_pages}",
                        content=page_text,
                        kind="pdf_page",
                        source_url=f"{fetch.final_url}#page={idx}",
                        token_estimate=count_tokens(page_text),
                    )
                )
                # Detect structured tables using layout-preserving extraction when available
                if len(tables) < 12:
                    try:
                        layout_text = page.extract_text(extraction_mode="layout") or raw_plain
                    except TypeError:
                        layout_text = raw_plain
                    except Exception:
                        layout_text = raw_plain
                    page_tables = extract_pdf_tables(layout_text, max_tables=2)
                    for t_idx, tbl_md in enumerate(page_tables, start=1):
                        tables.append(tbl_md)
                        sections.append(
                            SectionChunk(
                                heading=f"PDF Table {len(tables)} (Page {idx}/{num_pages})",
                                content=tbl_md,
                                kind="table",
                                source_url=f"{fetch.final_url}#page={idx}",
                                token_estimate=count_tokens(tbl_md),
                            )
                        )
        except Exception as exc:
            sections.append(
                SectionChunk(
                    heading="PDF Extraction Error",
                    content=f"Failed to parse PDF: {exc}",
                    kind="text",
                    source_url=fetch.final_url,
                    token_estimate=20,
                )
            )

        raw_tok = sum(s.token_estimate for s in sections if s.kind == "pdf_page") or sum(
            s.token_estimate for s in sections
        )
        return ExtractedContent(
            url=fetch.url,
            final_url=fetch.final_url,
            title=title,
            published_date=pub_date,
            modified_date=fetch.last_modified,
            accessed_at=fetch.accessed_at,
            extraction_method="pdf_selective+tables" if tables else "pdf_selective",
            sections=sections,
            tables=tables,
            raw_text_length=full_text_len,
            raw_token_estimate=raw_tok,
        )

    def _extract_html(self, fetch: FetchResult) -> ExtractedContent:
        html = fetch.text
        raw_token_est = count_tokens(html)
        soup = BeautifulSoup(html, "lxml")

        title = ""
        if soup.title and soup.title.string:
            title = _clean_ws(soup.title.string)
        og_title = soup.find("meta", attrs={"property": "og:title"})
        if og_title and og_title.get("content") and not title:
            title = _clean_ws(str(og_title["content"]))

        desc = ""
        meta_desc = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
        if meta_desc and meta_desc.get("content"):
            desc = _clean_ws(str(meta_desc["content"]))

        # 1. Structured Data (JSON-LD) BEFORE stripping scripts
        json_ld_items = _extract_json_ld(soup)
        ld_md, ld_specs, ld_prices, ld_pub, ld_mod, video_captions = _summarize_json_ld(json_ld_items)
        meta_pub, meta_mod = _extract_meta_dates(soup)
        pub_date = ld_pub or meta_pub
        mod_date = ld_mod or meta_mod or fetch.last_modified

        # 2. Extract video captions/track references before stripping
        for track in soup.find_all("track"):
            kind = (track.get("kind") or "").lower()
            src = track.get("src")
            if kind in ("subtitles", "captions") and src:
                video_captions.append(f"Subtitle track ({track.get('srclang', 'unknown')}): {urljoin(fetch.final_url, str(src))}")

        # 3. Extract image metadata (alt/caption/src) without downloading binaries
        images: list[dict[str, str]] = []
        for img in soup.find_all("img"):
            alt = _clean_ws(str(img.get("alt") or ""))
            src = str(img.get("src") or img.get("data-src") or "").strip()
            if alt and len(alt) >= 4 and src and not src.startswith("data:"):
                images.append({"alt": alt[:160], "src": urljoin(fetch.final_url, src)})
                if len(images) >= 20:
                    break

        # 4. Extract important links BEFORE aggressive pruning (for Completeness Check sub-page discovery!)
        links: list[dict[str, str]] = []
        seen_links: set[str] = set()
        for a in soup.find_all("a", href=True):
            href = str(a["href"]).strip()
            if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue
            abs_u = urljoin(fetch.final_url, href)
            a_text = _clean_ws(a.get_text(" ", strip=True))
            if abs_u not in seen_links and a_text and len(a_text) < 120:
                seen_links.add(abs_u)
                links.append({"text": a_text, "url": abs_u})
                if len(links) >= 120:
                    break

        # 5. Strip noise elements from soup for clean structural extraction
        for tag_name in NOISE_TAGS:
            for t in soup.find_all(tag_name):
                t.decompose()
        for t in list(soup.find_all(True)):
            if not getattr(t, "attrs", None):
                continue
            role = str(t.get("role") or "").lower()
            cls = " ".join(t.get("class") or [])
            el_id = str(t.get("id") or "")
            if role in NOISE_ROLES or t.name in ("nav", "footer", "aside"):
                # Keep footer only if it's small and contains contact info? No, contact pages have dedicated main content;
                # however keep elements with explicit contact/tel/email if no main exists.
                if t.name == "footer" and any(k in (t.get_text() or "").lower() for k in ("@", "tel:", "contact", "phone")):
                    continue
                t.decompose()
                continue
            if NOISE_CLASS_RE.search(f"{cls} {el_id}") and not PRESERVE_CLASS_RE.search(f"{cls} {el_id}"):
                # Never strip <main> or <article> or <body>
                if t.name not in ("body", "html", "main", "article"):
                    t.decompose()

        # 6. Extract tables and <dl> spec lists cleanly
        tables: list[str] = []
        for tbl in soup.find_all("table"):
            md_tbl = _html_table_to_markdown(tbl)
            if md_tbl and len(md_tbl) > 30:
                tables.append(md_tbl)

        dl_specs = _extract_dl_specs(soup)
        specs = {**dl_specs, **ld_specs}

        # 7. Extract main content via Trafilatura (best-in-class boilerplate removal)
        trafilatura_md = ""
        try:
            trafilatura_md = (
                trafilatura.extract(
                    html,
                    url=fetch.final_url,
                    output_format="markdown",
                    include_tables=True,
                    include_links=True,
                    include_formatting=True,
                    favor_recall=True,
                )
                or ""
            )
        except Exception:
            trafilatura_md = ""

        # Fallback / supplement from cleaned BeautifulSoup <main>/<article>/<body> when Trafilatura misses specs/catalog blocks
        main_root = soup.find("main") or soup.find("article") or soup.body or soup
        bs_text = _clean_ws(main_root.get_text("\n", strip=True)) if main_root else ""

        # Extract structured info panels (e.g., course metadata cards, spec sidebars) often skipped by Trafilatura
        info_panels: list[str] = []
        seen_panel_txt: set[str] = set()
        for panel in soup.find_all(["div", "section"], class_=re.compile(r"(course-info|product-info|info-panel|key-facts)", re.I)):
            ptxt = _clean_ws(panel.get_text("\n", strip=True))
            if 40 <= len(ptxt) <= 2500 and ptxt[:120] not in seen_panel_txt:
                seen_panel_txt.add(ptxt[:120])
                info_panels.append(ptxt)

        sections: list[SectionChunk] = []

        if info_panels:
            panel_blob = "\n\n".join(info_panels[:3])
            sections.append(
                SectionChunk(
                    heading="Structured Info Panel",
                    content=panel_blob,
                    kind="structured_data",
                    source_url=fetch.final_url,
                    token_estimate=count_tokens(panel_blob),
                )
            )

        if ld_md:
            sections.append(
                SectionChunk(
                    heading="Structured Data (JSON-LD / Schema.org)",
                    content=ld_md,
                    kind="structured_data",
                    source_url=fetch.final_url,
                    token_estimate=count_tokens(ld_md),
                )
            )

        if dl_specs:
            dl_lines = "\n".join(f"- **{k}**: {v}" for k, v in list(dl_specs.items())[:60])
            sections.append(
                SectionChunk(
                    heading="Specifications (Key-Value)",
                    content=dl_lines,
                    kind="structured_data",
                    source_url=fetch.final_url,
                    token_estimate=count_tokens(dl_lines),
                )
            )

        for idx, tbl_md in enumerate(tables[:15], start=1):
            sections.append(
                SectionChunk(
                    heading=f"Data Table {idx}",
                    content=tbl_md,
                    kind="table",
                    source_url=fetch.final_url,
                    token_estimate=count_tokens(tbl_md),
                )
            )

        if trafilatura_md and len(trafilatura_md) >= max(200, int(len(bs_text) * 0.15)):
            sections.extend(_split_markdown_into_sections(trafilatura_md, fetch.final_url, kind="text"))
        elif bs_text:
            # Build heading-based sections from cleaned DOM when page is catalog/product/SPA-SSR heavy
            dom_sections = self._extract_dom_sections(main_root, fetch.final_url)
            if dom_sections:
                sections.extend(dom_sections)
            else:
                sections.extend(_split_markdown_into_sections(bs_text[:25000], fetch.final_url, kind="text"))

        # Supplement with Trafilatura if DOM was chosen or vice versa when spec density is higher in BS
        if trafilatura_md and bs_text and len(SPEC_VALUE_RE.findall(bs_text)) > len(SPEC_VALUE_RE.findall(trafilatura_md)) * 2 + 5:
            dom_sections = self._extract_dom_sections(main_root, fetch.final_url)
            sections.extend(dom_sections[:20])

        # Capture prices from visible text as well
        text_prices = PRICE_RE.findall(trafilatura_md or bs_text[:15000])
        all_prices = list(dict.fromkeys(ld_prices + text_prices))[:30]

        return ExtractedContent(
            url=fetch.url,
            final_url=fetch.final_url,
            title=title,
            description=desc,
            published_date=pub_date,
            modified_date=mod_date,
            accessed_at=fetch.accessed_at,
            extraction_method="html_clean+jsonld" if ld_md else "html_clean",
            sections=sections,
            tables=tables,
            structured_data=json_ld_items[:10],
            prices=all_prices,
            specs=specs,
            links=links,
            images=images,
            video_captions=video_captions,
            raw_text_length=len(html),
            raw_token_estimate=raw_token_est,
        )

    @staticmethod
    def _extract_dom_sections(root: Tag, source_url: str) -> list[SectionChunk]:
        sections: list[SectionChunk] = []
        current_heading = "Main Content"
        buf: list[str] = []

        def flush() -> None:
            txt = _clean_ws("\n".join(buf))
            if txt and len(txt) >= 25:
                sections.append(
                    SectionChunk(
                        heading=current_heading,
                        content=txt[:2400],
                        kind="text",
                        source_url=source_url,
                        token_estimate=count_tokens(txt[:2400]),
                    )
                )

        for el in root.find_all(["h1", "h2", "h3", "h4", "p", "li"], recursive=True):
            txt = _clean_ws(el.get_text(" ", strip=True))
            if not txt:
                continue
            if el.name in ("h1", "h2", "h3", "h4"):
                flush()
                current_heading = txt[:120]
                buf = []
            else:
                if not buf or buf[-1] != txt:
                    buf.append(txt)
                    if sum(len(x) for x in buf) > 2000:
                        flush()
                        buf = []
        flush()
        return sections
