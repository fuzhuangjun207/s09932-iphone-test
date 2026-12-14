"""URL normalization, title fingerprints, dedup fingerprints."""
import hashlib, re, unicodedata
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, unquote

TRACKING_PARAMS = {"utm_source","utm_medium","utm_campaign","utm_term",
 "utm_content","spm","share_source","share_medium","from","ref","fbclid",
 "gclid","igshid","si","feature","vd_source","share_id","timestamp"}

def normalize_url(url):
    if not isinstance(url, str) or not url.strip():
        raise ValueError("url_required")
    parts = urlsplit(url.strip())
    if parts.scheme.lower() not in ("http","https"):
        raise ValueError(f"url_scheme_not_allowed:{parts.scheme}")
    host = (parts.hostname or "").lower()
    if not host:
        raise ValueError("url_host_required")
    if host.startswith("www."):
        host = host[4:]
    port = parts.port
    netloc = host
    if port and not ((parts.scheme.lower()=="http" and port==80) or
                     (parts.scheme.lower()=="https" and port==443)):
        netloc = f"{host}:{port}"
    path = unquote(parts.path or "/")
    path = re.sub(r"/{2,}", "/", path)
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    query = [(k,v) for k,v in parse_qsl(parts.query, keep_blank_values=True)
             if k.lower() not in TRACKING_PARAMS]
    query.sort()
    return urlunsplit((parts.scheme.lower(), netloc, path,
                       urlencode(query), ""))

def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def title_fingerprint(title):
    t = unicodedata.normalize("NFKC", str(title or "")).lower()
    t = re.sub(r"[\s\W_]+", "", t, flags=re.UNICODE)
    return sha256_text(t) if t else "unknown"

def url_fingerprint(normalized_url):
    return sha256_text(normalized_url)

def dedup_fingerprint(normalized_url, title="", creator=""):
    return sha256_text("|".join([normalized_url,
                                  title_fingerprint(title),
                                  str(creator or "unknown").strip().lower()]))

def file_sha256(data: bytes):
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("file_bytes_required_for_sha256")
    return hashlib.sha256(bytes(data)).hexdigest()
