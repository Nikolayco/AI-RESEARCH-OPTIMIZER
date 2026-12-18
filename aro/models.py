"""Core data models for AI Research Optimizer."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class HttpEvent:
    url: str
    method: str
    status_code: int
    wire_bytes: int
    decoded_bytes: int
    elapsed_ms: float
    content_type: str = ""
    from_cache: bool = False
    not_modified_304: bool = False
    error: str | None = None
    format_used: str = ""


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    total_tokens: int = 0
    token_source: str = "tiktoken_estimate"  # "api_usage" | "tiktoken_estimate"
    model: str = ""
    estimated_cost_usd: float | None = None
    actual_cost_usd: float | None = None


@dataclass
class TelemetrySummary:
    wire_bytes: int = 0
    decoded_bytes: int = 0
    http_requests: int = 0
    http_304_hits: int = 0
    local_cache_hits: int = 0
    pages_fetched: int = 0
    cache_bytes_reused: int = 0
    network_ms: float = 0.0
    extraction_ms: float = 0.0
    optimization_ms: float = 0.0
    total_ms: float = 0.0
    cpu_time_ms: float = 0.0
    peak_memory_kb: float = 0.0
    payload_tokens_estimated: int = 0
    raw_content_tokens_estimated: int = 0
    token_reduction_pct: float = 0.0
    token_usage: TokenUsage = field(default_factory=TokenUsage)
    events: list[HttpEvent] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DiscoveryProfile:
    origin: str
    target_url: str
    robots_allowed: bool = True
    robots_url: str | None = None
    crawl_delay: float | None = None
    sitemaps: list[str] = field(default_factory=list)
    llms_txt_url: str | None = None
    llms_txt_links: list[dict[str, str]] = field(default_factory=list)
    supports_markdown_negotiation: bool = False
    markdown_token_hint: int | None = None
    content_signal: str | None = None
    rss_feeds: list[str] = field(default_factory=list)
    api_endpoints: list[str] = field(default_factory=list)
    has_json_ld: bool = False
    preferred_strategy: str = "html_clean"
    strategy_rationale: str = ""
    candidate_urls: list[str] = field(default_factory=list)
    discovered_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FetchResult:
    url: str
    final_url: str
    status_code: int
    content_type: str
    body: bytes
    text: str
    format_used: str  # markdown_negotiated | llms_txt | json_api | rss | pdf | html | cache_local | cache_304 | error
    wire_bytes: int
    decoded_bytes: int
    elapsed_ms: float
    etag: str | None = None
    last_modified: str | None = None
    cache_control: str | None = None
    content_hash: str = ""
    from_cache: bool = False
    not_modified_304: bool = False
    changed_from_cache: bool = False
    diff_summary: str | None = None
    changed_sections: list[str] = field(default_factory=list)
    markdown_tokens_header: int | None = None
    accessed_at: str = field(default_factory=utc_now_iso)
    error: str | None = None
    fallback_chain: list[str] = field(default_factory=list)


@dataclass
class SectionChunk:
    heading: str
    content: str
    kind: str = "text"  # text | table | structured_data | pdf_page | caption | link_list
    source_url: str = ""
    score: float = 0.0
    token_estimate: int = 0
    is_changed: bool = False


@dataclass
class ExtractedContent:
    url: str
    final_url: str
    title: str = ""
    description: str = ""
    published_date: str | None = None
    modified_date: str | None = None
    accessed_at: str = field(default_factory=utc_now_iso)
    extraction_method: str = ""
    sections: list[SectionChunk] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    structured_data: list[dict[str, Any]] = field(default_factory=list)
    prices: list[str] = field(default_factory=list)
    specs: dict[str, str] = field(default_factory=dict)
    links: list[dict[str, str]] = field(default_factory=list)
    images: list[dict[str, str]] = field(default_factory=list)
    video_captions: list[str] = field(default_factory=list)
    raw_text_length: int = 0
    raw_token_estimate: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvidenceItem:
    claim_topic: str
    source_url: str
    content_date: str | None
    modified_date: str | None
    accessed_at: str
    extraction_method: str
    quote: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ConflictNotice:
    topic: str
    values: list[str]
    sources: list[str]
    note: str


@dataclass
class OptimizedContext:
    query: str
    markdown: str
    token_estimate: int
    raw_token_estimate: int
    reduction_pct: float
    kept_sections: int
    dropped_sections: int
    deduped_blocks: int
    conflicts: list[ConflictNotice] = field(default_factory=list)
    uncertainties: list[str] = field(default_factory=list)
    evidence: list[EvidenceItem] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FacetStatus:
    facet: str
    found: bool
    matched_terms: list[str] = field(default_factory=list)
    evidence_preview: str = ""


@dataclass
class CompletenessReport:
    required_facets: list[str]
    facet_statuses: list[FacetStatus]
    coverage_ratio: float
    missing_facets: list[str]
    followup_urls_tried: list[str] = field(default_factory=list)
    is_complete: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ResearchReport:
    query: str
    target_url: str
    discovery: DiscoveryProfile
    optimized_context: OptimizedContext
    completeness: CompletenessReport
    telemetry: TelemetrySummary
    pages_processed: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "target_url": self.target_url,
            "discovery": self.discovery.to_dict(),
            "optimized_context": self.optimized_context.to_dict(),
            "completeness": self.completeness.to_dict(),
            "telemetry": self.telemetry.to_dict(),
            "pages_processed": self.pages_processed,
            "warnings": self.warnings,
        }
