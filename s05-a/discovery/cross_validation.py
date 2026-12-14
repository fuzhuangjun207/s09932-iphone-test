"""S05-A.1 true cross-platform speech cross-validation helpers.

Metadata consistency (same claimed province / dialect point / title)
is NOT speech consistency.  This module provides the speech-level
comparisons that must exist before any ``speech_verified`` conclusion:

- transcript comparison (转写文本对照)
- lexical correspondence (词汇对应: word -> dialect form mappings)
- phonetic annotation comparison (声母/韵母/声调标注对照)
- a versioned audio-feature comparison interface (预留接口):
  ``AudioFeatureComparator`` is the contract; the bundled
  ``CosineAudioFeatureComparator`` only compares caller-supplied
  feature vectors (tests use hand-constructed synthetic vectors,
  labelled as fixtures and never counted as real data).  No real
  platform audio is downloaded or processed here.

Every automatic judgement returns a confidence in [0, 1], the method
name + version, and leaves evidence-source recording to the caller
(registry layer binds resource ids, original sources, independence
basis and approved evidence ids).  Similarity alone never confirms a
dialect point: the registry additionally requires independent
original sources and an independent human reviewer.
"""
import difflib, math, re, unicodedata

METHOD_VERSIONS = {
    "transcript": "transcript-similarity/v1",
    "lexical": "lexical-correspondence/v1",
    "phonetic_annotation": "phonetic-annotation/v1",
    "audio_feature": "audio-feature-cosine/v1",
}
SPEECH_COMPARISON_TYPES = tuple(METHOD_VERSIONS)


def _normalize_text(text):
    t = unicodedata.normalize("NFKC", str(text or "")).lower()
    return re.sub(r"[\s\W_]+", "", t, flags=re.UNICODE)


def compare_transcripts(left, right):
    """Character-level transcript similarity with confidence."""
    a, b = _normalize_text(left), _normalize_text(right)
    if not a or not b:
        return {"comparison_type": "transcript", "status": "insufficient",
                "similarity": None, "confidence": 0.0,
                "method": METHOD_VERSIONS["transcript"],
                "detail": "empty_transcript_cannot_compare"}
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    return {"comparison_type": "transcript", "status": "compared",
            "similarity": round(ratio, 6), "confidence": round(ratio, 6),
            "method": METHOD_VERSIONS["transcript"],
            "left_length": len(a), "right_length": len(b),
            "identical": a == b}


def compare_lexical(left, right):
    """Lexical correspondence: {gloss/word: dialect form} mappings.

    Only glosses present on both sides are compared; missing glosses
    lower coverage and therefore confidence."""
    if not isinstance(left, dict) or not isinstance(right, dict) \
            or not left or not right:
        return {"comparison_type": "lexical", "status": "insufficient",
                "similarity": None, "confidence": 0.0,
                "method": METHOD_VERSIONS["lexical"],
                "detail": "lexical_mapping_required"}
    shared = sorted(set(left) & set(right))
    if not shared:
        return {"comparison_type": "lexical", "status": "insufficient",
                "similarity": None, "confidence": 0.0,
                "method": METHOD_VERSIONS["lexical"],
                "detail": "no_shared_glosses", "shared_glosses": []}
    matches, mismatches = [], []
    for gloss in shared:
        entry = {"gloss": gloss, "left_form": left[gloss],
                 "right_form": right[gloss]}
        if _normalize_text(left[gloss]) == _normalize_text(right[gloss]):
            matches.append(entry)
        else:
            mismatches.append(entry)
    coverage = len(shared) / max(len(left), len(right))
    agreement = len(matches) / len(shared)
    return {"comparison_type": "lexical", "status": "compared",
            "similarity": round(agreement, 6),
            "confidence": round(agreement * coverage, 6),
            "method": METHOD_VERSIONS["lexical"],
            "shared_glosses": shared, "matches": matches,
            "mismatches": mismatches, "coverage": round(coverage, 6)}


_PHONETIC_FIELDS = ("initial", "final", "tone")


def compare_phonetic_annotations(left, right):
    """声母/韵母/声调 annotation comparison.

    Each side is a list of {"initial":..., "final":..., "tone":...}
    syllable annotations (aliases 声母/韵母/声调 accepted).  Reports
    per-dimension agreement so a tone-only mismatch is visible."""
    def norm(items):
        out = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            out.append({
                "initial": str(it.get("initial", it.get("声母", ""))).strip(),
                "final": str(it.get("final", it.get("韵母", ""))).strip(),
                "tone": str(it.get("tone", it.get("声调", ""))).strip(),
            })
        return out
    a, b = norm(left), norm(right)
    if not a or not b:
        return {"comparison_type": "phonetic_annotation",
                "status": "insufficient", "similarity": None,
                "confidence": 0.0,
                "method": METHOD_VERSIONS["phonetic_annotation"],
                "detail": "phonetic_annotation_required"}
    n = min(len(a), len(b))
    per_field = {}
    for field in _PHONETIC_FIELDS:
        agree = sum(1 for i in range(n) if a[i][field] == b[i][field])
        per_field[field] = {"agree": agree, "compared": n,
                            "agreement": round(agree / n, 6)}
    coverage = n / max(len(a), len(b))
    similarity = sum(v["agreement"] for v in per_field.values()) / 3
    return {"comparison_type": "phonetic_annotation", "status": "compared",
            "similarity": round(similarity, 6),
            "confidence": round(similarity * coverage, 6),
            "method": METHOD_VERSIONS["phonetic_annotation"],
            "per_dimension": per_field, "compared_syllables": n,
            "coverage": round(coverage, 6)}


class AudioFeatureComparator:
    """Versioned interface for audio-feature comparison (预留接口).

    Implementations must declare ``method``/``version`` and return a
    dict with similarity + confidence.  The base implementation
    refuses: without a real, reviewed feature extractor and lawfully
    obtained audio, no audio-feature judgement may be fabricated."""
    method = "audio-feature"
    version = "v0-unimplemented"

    def compare(self, left_features, right_features):
        raise NotImplementedError(
            "audio_feature_comparator_not_implemented_no_real_audio")


class CosineAudioFeatureComparator(AudioFeatureComparator):
    """Cosine similarity over caller-supplied feature vectors.

    For mechanism tests with hand-constructed synthetic vectors only;
    results must be labelled synthetic_fixture by the caller and
    never counted as real speech evidence."""
    method = "audio-feature-cosine"
    version = "v1"

    def compare(self, left_features, right_features):
        a = [float(x) for x in (left_features or [])]
        b = [float(x) for x in (right_features or [])]
        if not a or len(a) != len(b):
            return {"comparison_type": "audio_feature",
                    "status": "insufficient", "similarity": None,
                    "confidence": 0.0,
                    "method": f"{self.method}/{self.version}",
                    "detail": "feature_vectors_missing_or_length_mismatch"}
        dot = sum(x * y for x, y in zip(a, b))
        norm = math.sqrt(sum(x * x for x in a)) * \
            math.sqrt(sum(y * y for y in b))
        if norm == 0:
            return {"comparison_type": "audio_feature",
                    "status": "insufficient", "similarity": None,
                    "confidence": 0.0,
                    "method": f"{self.method}/{self.version}",
                    "detail": "zero_feature_vector"}
        sim = max(-1.0, min(1.0, dot / norm))
        return {"comparison_type": "audio_feature", "status": "compared",
                "similarity": round(sim, 6),
                "confidence": round(max(0.0, sim), 6),
                "method": f"{self.method}/{self.version}",
                "feature_dimension": len(a)}


def run_speech_comparison(comparison_type, left, right,
                          audio_comparator=None):
    """Dispatch one speech comparison; returns the judgement dict."""
    if comparison_type == "transcript":
        return compare_transcripts(left, right)
    if comparison_type == "lexical":
        return compare_lexical(left, right)
    if comparison_type == "phonetic_annotation":
        return compare_phonetic_annotations(left, right)
    if comparison_type == "audio_feature":
        comparator = audio_comparator or CosineAudioFeatureComparator()
        return comparator.compare(left, right)
    raise ValueError(f"unknown_speech_comparison_type:{comparison_type}")
