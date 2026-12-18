"""AI Research Optimizer: Stable v1.0 public Python API for low-token, verifiable web research."""

from aro.browser_fallback import is_empty_js_shell
from aro.cache import SmartCache
from aro.evaluator import (
    BlindPairwiseResult,
    RuleScore,
    evaluate_blind_pairwise,
    export_human_rubric_csv,
    score_rule_based,
    summarize_human_rubric_csv,
)
from aro.models import (
    CompletenessReport,
    ConflictNotice,
    DiscoveryProfile,
    EvidenceItem,
    ExtractedContent,
    FetchResult,
    OptimizedContext,
    ResearchReport,
    SectionChunk,
    TelemetrySummary,
    TokenUsage,
)
from aro.pipeline import ResearchPipeline
from aro.telemetry import count_tokens, estimate_cost_usd

__all__ = [
    "__version__",
    "BlindPairwiseResult",
    "CompletenessReport",
    "ConflictNotice",
    "DiscoveryProfile",
    "EvidenceItem",
    "ExtractedContent",
    "FetchResult",
    "OptimizedContext",
    "ResearchPipeline",
    "ResearchReport",
    "RuleScore",
    "SectionChunk",
    "SmartCache",
    "TelemetrySummary",
    "TokenUsage",
    "count_tokens",
    "estimate_cost_usd",
    "evaluate_blind_pairwise",
    "export_human_rubric_csv",
    "is_empty_js_shell",
    "score_rule_based",
    "summarize_human_rubric_csv",
]

__version__ = "1.0.0"
