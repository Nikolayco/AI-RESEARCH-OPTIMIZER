"""AI Research Optimizer: Universal low-cost web research engine for AI agents."""

from aro.browser_fallback import is_empty_js_shell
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
    TelemetrySummary,
)
from aro.pipeline import ResearchPipeline

__all__ = [
    "CompletenessReport",
    "ConflictNotice",
    "DiscoveryProfile",
    "EvidenceItem",
    "ExtractedContent",
    "FetchResult",
    "OptimizedContext",
    "ResearchPipeline",
    "ResearchReport",
    "TelemetrySummary",
]

__version__ = "0.3.0"
