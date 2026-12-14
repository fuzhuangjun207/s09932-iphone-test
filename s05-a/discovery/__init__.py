"""S05-A nationwide dialect resource discovery (metadata only).

S05-A.1: evidence-bound authorizations, split speaker permissions,
speech-level cross-validation, confirmed independent-source stats,
per-use license evaluation.
S05-A.2: claimed identity never counts as confirmed (confirmed needs
bound identity evidence), per-side speech-comparison evidence binding,
reviewer-string identity limitation (isolated test only)."""
from .channels import load_channels, validate_channels, channel_ids
from .regions import region_nodes, validate_hierarchy, load_regions_raw
from .search_plan import KEYWORDS, generate_search_plan, plan_summary
from .registry import (Registry, GateError, DuplicateError,
                       production_stats, SPEAKER_D_SCOPES,
                       VOICE_PURPOSE_SCOPES, AUTH_SCOPES,
                       CREATOR_IDENTITY_STATUSES,
                       IDENTITY_EVIDENCE_KINDS, SPEECH_EVIDENCE_KINDS,
                       REVIEWER_IDENTITY_LIMITATION)
from .licenses import evaluate_license, normalize_license
from .compliance import check_access_method, ComplianceError
from .cross_validation import (compare_transcripts, compare_lexical,
                               compare_phonetic_annotations,
                               run_speech_comparison,
                               AudioFeatureComparator,
                               CosineAudioFeatureComparator,
                               SPEECH_COMPARISON_TYPES)
__all__ = ["load_channels", "validate_channels", "channel_ids",
           "region_nodes", "validate_hierarchy", "load_regions_raw",
           "KEYWORDS", "generate_search_plan", "plan_summary",
           "Registry", "GateError", "DuplicateError", "production_stats",
           "SPEAKER_D_SCOPES", "VOICE_PURPOSE_SCOPES", "AUTH_SCOPES",
           "CREATOR_IDENTITY_STATUSES", "IDENTITY_EVIDENCE_KINDS",
           "SPEECH_EVIDENCE_KINDS", "REVIEWER_IDENTITY_LIMITATION",
           "evaluate_license", "normalize_license",
           "check_access_method", "ComplianceError",
           "compare_transcripts", "compare_lexical",
           "compare_phonetic_annotations", "run_speech_comparison",
           "AudioFeatureComparator", "CosineAudioFeatureComparator",
           "SPEECH_COMPARISON_TYPES"]
