"""AI Research Optimizer: Universal low-cost web research engine for AI agents."""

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

__version__ = "0.1.0"
