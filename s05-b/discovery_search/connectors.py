"""S05-B real public-resource search connectors.

Compliance model: only official public APIs / public catalogues /
public search-result records supplied by a lawful search入口 are
accepted.  Platforms without a lawful automated search API for this
use (Douyin/Kuaishou/WeChat Channels/Xiaohongshu/X/Tieba ...) are
recorded as manual/public-search-record channels: the system stores
the search record and candidate public links, it never bypasses
login, paywall, captcha, access control or anti-bot measures, and it
never downloads/extracts/trains on discovered media.

Transport is injectable for tests.  The default transport uses
urllib against the documented public API endpoints below with a
descriptive User-Agent and honours HTTP 429 (recorded as a search
failure with retry_after; never retried aggressively).
"""
import json, time, urllib.parse, urllib.request, urllib.error

# channel_id -> access assessment (verified 2026-12-14 against the
# S05-A channel catalogue; automation only where a public API exists)
CHANNEL_ACCESS = {
 "douyin": {"mode":"manual_public_search_record","api":None,
   "basis":"no general lawful automated search API for this use; platform search is login/anti-bot protected",
   "restriction":"record public links/metadata only; no download/extract/train"},
 "kuaishou": {"mode":"manual_public_search_record","api":None,
   "basis":"open platform APIs require app approval and do not grant content search/download for this use",
   "restriction":"record public links/metadata only"},
 "bilibili": {"mode":"public_search_record","api":None,
   "basis":"public web search index / manual station search; no reliance on undocumented endpoints",
   "restriction":"record BV links/metadata only; no download/extract/train"},
 "wechat_channels": {"mode":"manual_only","api":None,
   "basis":"no public web search入口; in-app manual search only",
   "restriction":"manual link registration only"},
 "xiaohongshu": {"mode":"manual_public_search_record","api":None,
   "basis":"search largely login-gated; no lawful automated search API",
   "restriction":"record public links/metadata only"},
 "baidu_tieba": {"mode":"manual_public_search_record","api":None,
   "basis":"public pages indexed by search engines; no official content-search API",
   "restriction":"record public links/metadata only"},
 "local_forums_sites": {"mode":"public_search_record","api":None,
   "basis":"public pages via search-engine index; per-site terms/robots",
   "restriction":"metadata only unless site licence says otherwise"},
 "podcast_platforms": {"mode":"public_catalogue_record","api":None,
   "basis":"public programme pages/RSS catalogue metadata",
   "restriction":"RSS availability is not download/train authorization"},
 "local_broadcast_tv": {"mode":"public_catalogue_record","api":None,
   "basis":"official programme catalogues",
   "restriction":"broadcaster rights; metadata only"},
 "universities_research": {"mode":"public_search_record","api":"OpenAlex public API for works metadata",
   "basis":"institution public pages + OpenAlex (CC0 metadata)",
   "restriction":"papers/data use per publisher/institution terms"},
 "government_culture": {"mode":"public_catalogue_record","api":None,
   "basis":"government public catalogues",
   "restriction":"per-resource rights check; metadata only by default"},
 "github": {"mode":"official_public_api","api":"GET https://api.github.com/search/repositories",
   "basis":"GitHub REST API public search; unauthenticated rate limits honoured",
   "restriction":"repository licence decides use; no licence = all rights reserved"},
 "x_twitter": {"mode":"manual_public_search_record","api":None,
   "basis":"official API requires paid/approved access; not used",
   "restriction":"record public links/metadata only"},
 "reddit": {"mode":"manual_public_search_record","api":None,
   "basis":"official API requires registration/terms; not used in this phase",
   "restriction":"record public links/metadata only"},
 "search_engines": {"mode":"public_search_record","api":None,
   "basis":"lawful public search入口 results recorded with query/time",
   "restriction":"search engine grants no rights in target content"},
 "huggingface_datasets": {"mode":"official_public_api","api":"GET https://huggingface.co/api/datasets?search=",
   "basis":"HF Hub public API for public dataset metadata",
   "restriction":"dataset card licence + gated terms decide use"},
 "kaggle_datasets": {"mode":"manual_public_search_record","api":None,
   "basis":"download requires account; catalogue metadata only",
   "restriction":"per-dataset licence"},
 "zenodo": {"mode":"official_public_api","api":"GET https://zenodo.org/api/records?q=",
   "basis":"Zenodo public REST API metadata",
   "restriction":"per-record licence; restricted records not downloaded"},
 "openslr": {"mode":"public_catalogue_record","api":None,
   "basis":"public resource catalogue pages",
   "restriction":"per-resource licence, often research-only"},
}

class SearchFailure(Exception):
    def __init__(self, channel_id, query, reason, retry_after=None):
        self.channel_id, self.query = channel_id, query
        self.reason, self.retry_after = reason, retry_after
        super().__init__(f"{channel_id}:{reason}")

def _default_transport(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "s05b-dialect-discovery/1.0 (public metadata search)",
        "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode("utf-8")), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, {}, dict(e.headers or {})

class SearchConnector:
    """Official-public-API search for github/huggingface/zenodo/openalex.

    Every result is a *candidate link + metadata* only.  Nothing is
    downloaded.  429/403/timeout raise SearchFailure so the caller
    records the failure instead of inventing results.
    """
    def __init__(self, transport=None):
        self.transport = transport or _default_transport

    def _get(self, channel_id, query, url):
        try:
            status, payload, headers = self.transport(url)
        except Exception as e:
            raise SearchFailure(channel_id, query,
                                f"transport_error:{type(e).__name__}")
        if status == 429:
            raise SearchFailure(channel_id, query, "rate_limited_http_429",
                                retry_after=(headers or {}).get("Retry-After"))
        if status != 200:
            raise SearchFailure(channel_id, query, f"http_{status}")
        return payload

    def search(self, channel_id, query, limit=10):
        if channel_id not in CHANNEL_ACCESS:
            raise ValueError(f"unknown_channel:{channel_id}")
        access = CHANNEL_ACCESS[channel_id]
        if access["mode"] != "official_public_api" and channel_id != "universities_research":
            raise SearchFailure(channel_id, query,
                "no_lawful_automated_search_api_manual_public_search_record_only")
        q = urllib.parse.quote(query)
        if channel_id == "github":
            url = f"https://api.github.com/search/repositories?q={q}&per_page={limit}"
            data = self._get(channel_id, query, url)
            return [{"url": it["html_url"], "title": it.get("full_name","unknown"),
                     "creator_name": (it.get("owner") or {}).get("login","unknown"),
                     "published_at": it.get("created_at","unknown"),
                     "content_type": "repository",
                     "description": it.get("description") or "unknown",
                     "license": ((it.get("license") or {}).get("spdx_id")
                                 or "unknown_no_license_all_rights_reserved")}
                    for it in data.get("items", [])[:limit]]
        if channel_id == "huggingface_datasets":
            url = f"https://huggingface.co/api/datasets?search={q}&limit={limit}"
            data = self._get(channel_id, query, url)
            out = []
            for it in (data if isinstance(data, list) else [])[:limit]:
                card = it.get("cardData") or {}
                out.append({"url": "https://huggingface.co/datasets/" + it["id"],
                    "title": it["id"], "creator_name": it.get("author","unknown"),
                    "published_at": it.get("createdAt","unknown"),
                    "content_type": "dataset",
                    "description": "unknown",
                    "license": card.get("license") or "unknown",
                    "gated": bool(it.get("gated"))})
            return out
        if channel_id == "zenodo":
            url = f"https://zenodo.org/api/records?q={q}&size={limit}"
            data = self._get(channel_id, query, url)
            hits = ((data.get("hits") or {}).get("hits") or [])[:limit]
            return [{"url": (it.get("links") or {}).get("html")
                             or f"https://zenodo.org/records/{it.get('id')}",
                     "title": (it.get("metadata") or {}).get("title","unknown"),
                     "creator_name": "unknown",
                     "published_at": (it.get("metadata") or {}).get(
                         "publication_date","unknown"),
                     "content_type": "research_record",
                     "description": "unknown",
                     "license": str((it.get("metadata") or {}).get("license")
                                    or "unknown")}
                    for it in hits]
        if channel_id == "universities_research":
            url = f"https://api.openalex.org/works?search={q}&per-page={limit}"
            data = self._get(channel_id, query, url)
            return [{"url": it.get("doi") or it.get("id"),
                     "title": it.get("display_name","unknown"),
                     "creator_name": "unknown",
                     "published_at": str(it.get("publication_year") or "unknown"),
                     "content_type": "research_work",
                     "description": "unknown", "license": "unknown"}
                    for it in data.get("results", [])[:limit]
                    if it.get("doi") or it.get("id")]
        raise SearchFailure(channel_id, query, "connector_not_implemented")
