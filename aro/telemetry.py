"""Telemetry, tokenizer estimation, and cost tracking (Component H)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import tiktoken

from aro.models import HttpEvent, TelemetrySummary, TokenUsage

# Approximate list prices per 1M tokens (USD) for transparent estimation when API does not report cost
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    # (input_usd_per_1m, output_usd_per_1m)
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-sonnet-4-5": (3.00, 15.00),
    "gpt-5-mini": (0.25, 2.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gemini-2.5-flash": (0.15, 0.60),
    "default": (1.00, 5.00),
}


@lru_cache(maxsize=4)
def _get_encoding(encoding_name: str = "cl100k_base") -> tiktoken.Encoding:
    return tiktoken.get_encoding(encoding_name)


def count_tokens(text: str, encoding_name: str = "cl100k_base") -> int:
    """Count tokens deterministically via tiktoken (always labeled as estimate if not from API)."""
    if not text:
        return 0
    enc = _get_encoding(encoding_name)
    return len(enc.encode(text, disallowed_special=()))


def estimate_cost_usd(
    prompt_tokens: int,
    completion_tokens: int = 0,
    model: str = "default",
) -> float:
    """Estimate USD cost using published list pricing per 1M tokens."""
    in_price, out_price = MODEL_PRICING_PER_1M.get(model, MODEL_PRICING_PER_1M["default"])
    return round((prompt_tokens / 1_000_000) * in_price + (completion_tokens / 1_000_000) * out_price, 6)


class TelemetryTracker:
    """Accumulates HTTP, cache, extraction, timing, and token telemetry for a research session."""

    def __init__(self, model: str = "default") -> None:
        self.summary = TelemetrySummary()
        self.summary.token_usage.model = model

    def record_http(self, event: HttpEvent) -> None:
        self.summary.events.append(event)
        if not event.from_cache:
            self.summary.http_requests += 1
            self.summary.wire_bytes += event.wire_bytes
            self.summary.decoded_bytes += event.decoded_bytes
            self.summary.network_ms += event.elapsed_ms
            if event.not_modified_304:
                self.summary.http_304_hits += 1
        else:
            self.summary.local_cache_hits += 1

    def record_cache_reuse(self, reused_bytes: int) -> None:
        self.summary.cache_bytes_reused += reused_bytes

    def record_page_fetched(self) -> None:
        self.summary.pages_fetched += 1

    def set_payload_tokens(self, raw_tokens: int, optimized_tokens: int) -> None:
        self.summary.raw_content_tokens_estimated = raw_tokens
        self.summary.payload_tokens_estimated = optimized_tokens
        if raw_tokens > 0:
            self.summary.token_reduction_pct = round(
                max(0.0, (1.0 - (optimized_tokens / raw_tokens)) * 100.0), 2
            )
        else:
            self.summary.token_reduction_pct = 0.0
        # Populate estimate unless real API usage is later attached
        if self.summary.token_usage.token_source != "api_usage":
            self.summary.token_usage.prompt_tokens = optimized_tokens
            self.summary.token_usage.total_tokens = optimized_tokens
            self.summary.token_usage.token_source = "tiktoken_estimate"
            self.summary.token_usage.estimated_cost_usd = estimate_cost_usd(
                optimized_tokens, 0, self.summary.token_usage.model
            )

    def attach_api_usage(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        model: str,
        cache_read_tokens: int = 0,
        cache_creation_tokens: int = 0,
        actual_cost_usd: float | None = None,
    ) -> None:
        """Attach ground-truth LLM API usage records, clearly marking token_source='api_usage'."""
        self.summary.token_usage = TokenUsage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cache_read_tokens=cache_read_tokens,
            cache_creation_tokens=cache_creation_tokens,
            total_tokens=prompt_tokens + completion_tokens + cache_read_tokens + cache_creation_tokens,
            token_source="api_usage",
            model=model,
            estimated_cost_usd=estimate_cost_usd(prompt_tokens, completion_tokens, model),
            actual_cost_usd=actual_cost_usd,
        )

    def finalize(
        self,
        extraction_ms: float,
        optimization_ms: float,
        total_ms: float,
        cpu_time_ms: float = 0.0,
        peak_memory_kb: float = 0.0,
    ) -> TelemetrySummary:
        self.summary.extraction_ms = round(extraction_ms, 2)
        self.summary.optimization_ms = round(optimization_ms, 2)
        self.summary.network_ms = round(self.summary.network_ms, 2)
        self.summary.total_ms = round(total_ms, 2)
        self.summary.cpu_time_ms = round(cpu_time_ms, 2)
        self.summary.peak_memory_kb = round(peak_memory_kb, 2)
        return self.summary

    def to_dict(self) -> dict[str, Any]:
        return self.summary.to_dict()
