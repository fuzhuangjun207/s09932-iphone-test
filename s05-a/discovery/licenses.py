"""GitHub / open-dataset license checker (pure decision logic).

S05-A.1 remediation: permissions are evaluated PER USE, never collapsed
into a single "training allowed" flag.  Download/save, transcription,
modification/annotation, AI training, commercial use and redistribution
are separate questions with separate answers (e.g. ND permits verbatim
redistribution but not transcription/annotation/training derivatives;
NC permits non-commercial training but not commercial use).

Rules:
- No license / unclear license = all rights reserved by default:
  no download, no transcription, no annotation, no training,
  no commercial use, no redistribution.
- NC / SA / ND / custom / third-party-voice conditions are flagged
  ``manual_review_required`` with explicit reasons; a human reviewer
  must acknowledge the conditions before the check can be approved
  (registry layer).
- A license NEVER proves the uploader had authority over every
  speaker's voice / personal information.  Speaker consent (personal
  information, voice AI training, voice cloning, ...) is checked
  separately in the authorization gate and can never be substituted
  by a license, however permissive.
- License evidence must be actual file bytes re-hashed (registry
  layer); a bare claimed hash is never sufficient.
This module only classifies; it downloads nothing.
"""

# Canonical per-use permission keys.
LICENSE_USES = ("download_save", "transcription", "manual_annotation",
                "audio_extraction", "ai_training", "commercial_use",
                "public_display", "redistribution")
# Uses a copyright/data license can never grant on its own: they need
# the speaker's own explicit authorization.
SPEAKER_ONLY_USES = ("personal_info_processing", "voice_cloning",
                     "synthetic_voice_timbre", "external_voice_generation")

# license -> per-use permissions dict.
# transcription / manual_annotation / audio_extraction / ai_training
# create derivatives or adaptations, so ND forbids them while still
# permitting verbatim download/redistribution.
def _perms(download, transcription, annotation, extraction, training,
           commercial, display, redistribution):
    return dict(zip(LICENSE_USES, (download, transcription, annotation,
                                    extraction, training, commercial,
                                    display, redistribution)))

_ALL = _perms(True, True, True, True, True, True, True, True)
_NC = _perms(True, True, True, True, True, False, True, True)
_ND = _perms(True, False, False, False, False, True, True, True)
_NC_ND = _perms(True, False, False, False, False, False, True, True)
_NONE = _perms(False, False, False, False, False, False, False, False)

LICENSE_PERMISSIONS = {
    "MIT": dict(_ALL),
    "Apache-2.0": dict(_ALL),
    "BSD-3-Clause": dict(_ALL),
    "CC0-1.0": dict(_ALL),
    "CC-BY-4.0": dict(_ALL),
    "CC-BY-SA-4.0": dict(_ALL),          # share-alike condition
    "CC-BY-NC-4.0": dict(_NC),           # NC: no commercial use
    "CC-BY-NC-SA-4.0": dict(_NC),
    "CC-BY-ND-4.0": dict(_ND),           # ND: no derivatives
    "CC-BY-NC-ND-4.0": dict(_NC_ND),
    "GPL-3.0": dict(_ALL),               # copyleft condition
    "none": dict(_NONE),
    "unknown": dict(_NONE),
    "custom": dict(_NONE),               # until human legal review
}
ATTRIBUTION_REQUIRED = {
    "MIT": True, "Apache-2.0": True, "BSD-3-Clause": True,
    "CC0-1.0": False, "CC-BY-4.0": True, "CC-BY-SA-4.0": True,
    "CC-BY-NC-4.0": True, "CC-BY-NC-SA-4.0": True,
    "CC-BY-ND-4.0": True, "CC-BY-NC-ND-4.0": True,
    "GPL-3.0": True, "none": False, "unknown": False, "custom": False,
}
# Backwards-compatible summary tuples (commercial, redistribution,
# ai_training, attribution) derived from the per-use table.
LICENSE_RULES = {
    lic: (p["commercial_use"], p["redistribution"], p["ai_training"],
          ATTRIBUTION_REQUIRED[lic])
    for lic, p in LICENSE_PERMISSIONS.items()
}
ALIASES = {"cc0": "CC0-1.0", "cc-by": "CC-BY-4.0", "cc-by-sa": "CC-BY-SA-4.0",
           "cc-by-nc": "CC-BY-NC-4.0", "cc-by-nc-sa": "CC-BY-NC-SA-4.0",
           "cc-by-nd": "CC-BY-ND-4.0", "cc-by-nc-nd": "CC-BY-NC-ND-4.0",
           "apache": "Apache-2.0", "apache2": "Apache-2.0", "mit": "MIT",
           "no-license": "none", "no_license": "none",
           "unlicensed": "none", "": "unknown"}
USE_ALIASES = {"download": "download_save", "commercial": "commercial_use",
               "training": "ai_training", "annotate": "manual_annotation",
               "modification": "manual_annotation",
               "modify": "manual_annotation"}


def normalize_license(name):
    if name is None:
        return "unknown"
    key = str(name).strip()
    if key in LICENSE_PERMISSIONS:
        return key
    return ALIASES.get(key.lower(), "custom" if key else "unknown")


def normalize_use(use):
    return USE_ALIASES.get(use, use)


def evaluate_license(name, intended_use="ai_training",
                     contains_third_party_voice=False):
    """Per-use license evaluation.

    ``intended_use`` is one of LICENSE_USES (aliases accepted),
    ``browse_metadata``, or a speaker-only use (always False here:
    a license cannot grant it).  Returns the full per-use
    ``permissions`` dict plus manual-review flags; the legacy
    ``*_allowed`` keys are kept for compatibility but are each
    derived from their own per-use entry, never from training.
    """
    lic = normalize_license(name)
    permissions = dict(LICENSE_PERMISSIONS[lic])
    attribution = ATTRIBUTION_REQUIRED[lic]
    conditions = []
    manual_review_reasons = []
    if lic in ("none", "unknown"):
        conditions.append("no_or_unclear_license_default_all_rights_reserved")
        manual_review_reasons.append("no_or_unclear_license")
    if lic == "custom":
        conditions.append("custom_license_requires_human_legal_review")
        manual_review_reasons.append("custom_license_terms")
    if "NC" in lic:
        conditions.append("noncommercial_only")
        manual_review_reasons.append("cc_nc_noncommercial_condition")
    if lic.endswith("SA-4.0") or lic == "GPL-3.0":
        conditions.append("share_alike" if lic.endswith("SA-4.0")
                          else "copyleft")
        manual_review_reasons.append("share_alike_or_copyleft_condition")
    if "ND" in lic:
        conditions.append("no_derivatives")
        manual_review_reasons.append("cc_nd_no_derivatives_condition")
    if attribution:
        conditions.append("attribution_required")
    if contains_third_party_voice:
        conditions.append("contains_third_party_voice_speaker_rights_unproven")
        manual_review_reasons.append("contains_third_party_voice")
    use = normalize_use(intended_use)
    if use == "browse_metadata":
        use_allowed = True
    elif use in SPEAKER_ONLY_USES:
        # A license can never grant speaker personal-information or
        # voice-cloning/synthesis rights.
        use_allowed = False
        conditions.append("speaker_only_use_license_cannot_grant")
    elif use in permissions:
        use_allowed = permissions[use]
    else:
        raise ValueError(f"unknown_intended_use:{intended_use}")
    return {
        "license": lic,
        "permissions": permissions,
        "download_save_allowed": permissions["download_save"],
        "transcription_allowed": permissions["transcription"],
        "manual_annotation_allowed": permissions["manual_annotation"],
        "audio_extraction_allowed": permissions["audio_extraction"],
        "ai_training_allowed": permissions["ai_training"],
        "commercial_allowed": permissions["commercial_use"],
        "public_display_allowed": permissions["public_display"],
        "redistribution_allowed": permissions["redistribution"],
        "download_allowed_by_license": permissions["download_save"],
        "attribution_required": attribution,
        "intended_use": intended_use,
        "intended_use_normalized": use,
        "intended_use_allowed": use_allowed,
        "conditions": conditions,
        "manual_review_required": bool(manual_review_reasons),
        "manual_review_reasons": manual_review_reasons,
        "contains_third_party_voice": bool(contains_third_party_voice),
        "speaker_consent_separately_required": True,
        "license_proves_uploader_authority_over_speakers": False,
        "note": ("许可证只覆盖上传者有权许可的权利，不证明上传者有权"
                 "授权所有说话人的声音/个人信息；说话人授权须另行核实。"
                 "各用途（下载保存/转写/修改标注/AI训练/商用/再分发）"
                 "分别判断，不统一映射为训练权限。"),
    }
