"""Channel catalog loading/validation (S05-A)."""
import json, pathlib
DATA = pathlib.Path(__file__).parent.parent / "data"
REQUIRED_FIELDS = ["id","category","platform_name","official_entry",
 "public_search_method","manual_login_required",
 "legal_download_or_license_channel","applicable_permissions",
 "usage_restrictions","source_verification_method","public_visibility_note"]

def load_channels():
    data = json.loads((DATA/"channels.json").read_text(encoding="utf-8"))
    return data["channels"]

def validate_channels(channels=None):
    channels = load_channels() if channels is None else channels
    errors = []
    if len(channels) < 15:
        errors.append(f"channel_count_below_15:{len(channels)}")
    ids = [c.get("id") for c in channels]
    if len(ids) != len(set(ids)):
        errors.append("duplicate_channel_id")
    for c in channels:
        for f in REQUIRED_FIELDS:
            if not str(c.get(f) or "").strip():
                errors.append(f"missing_field:{c.get('id')}:{f}")
        if "公开可见不等于" not in str(c.get("public_visibility_note","")):
            errors.append(f"public_visibility_note_missing:{c.get('id')}")
    return errors

def channel_ids():
    return [c["id"] for c in load_channels()]
