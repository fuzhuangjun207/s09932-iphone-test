"""Compliance allow/deny lists. This module never downloads, contacts,
pays, or trains; it only validates discovery/registration methods."""

ALLOWED_ACCESS_METHODS = {
    "public_search_entry",            # lawful public search entry, manual
    "platform_api_authorized",        # platform-permitted API, within terms
    "public_catalog",                 # public directory/catalog listing
    "manual_public_page_registration",# registering a public page link+metadata
    "authorized_contribution_intake", # explicitly authorized contribution
    "open_dataset_catalog",           # public dataset catalog metadata
    "search_engine_public_query",     # manual public search-engine query
}
FORBIDDEN_ACCESS_METHODS = {
    "bypass_login", "bypass_paywall", "bypass_access_control",
    "bypass_anti_crawl", "unauthorized_bulk_download",
    "unauthorized_audio_extraction", "unauthorized_ai_training",
    "contact_creator", "contact_speaker", "contact_institution",
    "send_authorization_request", "purchase_data", "pay_fee",
    "scrape_search_results_automated", "credential_sharing",
    "cookie_export_reuse",
}

class ComplianceError(ValueError):
    pass

def check_access_method(method):
    if method in FORBIDDEN_ACCESS_METHODS:
        raise ComplianceError(f"forbidden_access_method:{method}")
    if method not in ALLOWED_ACCESS_METHODS:
        raise ComplianceError(f"unknown_access_method_rejected:{method}")
    return method
