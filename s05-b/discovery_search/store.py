"""S05-B search-run store + candidate import into the S05-A registry.

Search records and candidate resources are strictly separate tables.
Importing a candidate only ever creates a gate-A registry resource:
public visibility is not authorization, and download / audio
extraction / transcription / training stay blocked by the S05-A
gates until creator + speaker + third-party authorization evidence
is independently approved.  Re-importing the same batch is
idempotent (normalized-URL dedup links to the existing resource).
Unknown region/dialect/speaker stays "unknown" -- never invented.
"""
import hashlib, json, pathlib, sqlite3, sys, time, uuid

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "s05-a"))
from discovery.registry import Registry, GateError  # noqa: E402

SCHEMA = """
CREATE TABLE IF NOT EXISTS search_runs(
 run_id TEXT PRIMARY KEY, channel_id TEXT, query_text TEXT,
 searched_at TEXT, interface TEXT, status TEXT,
 result_count INTEGER, candidate_count INTEGER,
 failure_reason TEXT, retry_after TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS search_result_links(
 id TEXT PRIMARY KEY, run_id TEXT, url TEXT, normalized_url TEXT,
 title TEXT, resource_id TEXT, dedup_status TEXT, created_at TEXT,
 UNIQUE(run_id, normalized_url));
"""

def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

class SearchStore:
    def __init__(self, db_path=":memory:", registry=None):
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.registry = registry or Registry(":memory:")

    def record_run(self, *, channel_id, query_text, interface,
                   status="searched_found_candidate", result_count=0,
                   candidate_count=0, failure_reason=None,
                   retry_after=None, note="", searched_at=None):
        if status not in ("searched_found_candidate","searched_no_result",
                          "searched_inconclusive","search_failed",
                          "access_limited_manual_only"):
            raise ValueError(f"invalid_search_status:{status}")
        run_id = "srun-" + hashlib.sha256(
            f"{channel_id}|{query_text}|{searched_at or _now()}".encode()
        ).hexdigest()[:20]
        self.conn.execute(
            "INSERT OR IGNORE INTO search_runs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, channel_id, query_text, searched_at or _now(),
             interface, status, result_count, candidate_count,
             failure_reason, retry_after, note))
        self.conn.commit()
        return run_id

    def import_candidate(self, run_id, cand, submitted_by="s05b-search"):
        """Register one candidate link at gate A; dedup by normalized URL."""
        from discovery.dedup import normalize_url
        url = cand["url"]
        normalized = normalize_url(url)
        existing_link = self.conn.execute(
            "SELECT resource_id FROM search_result_links WHERE normalized_url=?",
            (normalized,)).fetchone()
        res = self.registry.register_resource(
            url=url, channel_id=cand["channel_id"],
            title=cand.get("title","unknown"),
            creator_name=cand.get("creator_name","unknown"),
            published_at=cand.get("published_at","unknown"),
            content_type=cand.get("content_type","unknown"),
            candidate_province=cand.get("candidate_province","unknown"),
            candidate_city=cand.get("candidate_city","unknown"),
            candidate_county=cand.get("candidate_county","unknown"),
            candidate_township=cand.get("candidate_township","unknown"),
            candidate_dialect_point=cand.get("candidate_dialect_point","unknown"),
            region_basis=cand.get("region_basis","unknown"),
            region_confidence=cand.get("region_confidence","unknown"),
            source_evidence=cand.get("source_evidence",
                f"search_run:{run_id};query:{cand.get('search_keyword','unknown')}"),
            access_method="manual_public_page_registration",
            submitted_by=submitted_by, on_duplicate="link")
        dedup = "duplicate_linked_existing" if res.get("duplicate") else "new"
        self.conn.execute(
            "INSERT OR IGNORE INTO search_result_links VALUES (?,?,?,?,?,?,?,?)",
            ("slink-" + uuid.uuid4().hex[:20], run_id, url, normalized,
             cand.get("title","unknown"), res["id"], dedup, _now()))
        self.conn.commit()
        return {"resource_id": res["id"], "dedup_status": dedup,
                "gate_state": "A",
                "previously_seen": bool(existing_link)}

    def stats(self):
        def c(sql, a=()):
            return self.conn.execute(sql, a).fetchone()[0]
        reg = self.registry.stats()
        return {
            "search_runs_executed": c("SELECT COUNT(*) FROM search_runs"),
            "search_runs_by_status": {r[0]: r[1] for r in self.conn.execute(
                "SELECT status,COUNT(*) FROM search_runs GROUP BY status")},
            "search_result_links_recorded": c(
                "SELECT COUNT(*) FROM search_result_links"),
            "candidate_resource_links": reg["candidate_resource_links"],
            "candidate_links_by_channel": reg["candidate_links_by_channel"],
            "deduped_resource_count": reg["deduped_resource_count"],
            "authorized_resources": reg["authorized_resources"],
            "verified_real_dialect_resources":
                reg["verified_real_dialect_resources"],
            "trainable_data": reg["trainable_data"],
            "real_dialect_points": reg["real_dialect_points"],
            "confirmed_independent_source_count":
                reg["independent_source_count"],
            "note": ("search runs and candidate links are NOT real dialect "
                     "data; all candidates gate A, unauthorized for "
                     "download/extract/transcribe/train"),
        }

def import_search_batch(store, batch, submitted_by="s05b-search"):
    """Import a recorded real-search batch (runs + candidates).

    Idempotent: re-importing yields duplicate_linked_existing for
    every candidate and creates no new resources.
    """
    run_ids, imported = {}, []
    for run in batch.get("search_runs", []):
        run_ids[run["key"]] = store.record_run(
            channel_id=run["channel_id"], query_text=run["query_text"],
            interface=run["interface"], status=run["status"],
            result_count=run.get("result_count", 0),
            candidate_count=run.get("candidate_count", 0),
            failure_reason=run.get("failure_reason"),
            retry_after=run.get("retry_after"),
            note=run.get("note",""), searched_at=run.get("searched_at"))
    for cand in batch.get("candidates", []):
        run_id = run_ids[cand["search_run_key"]]
        imported.append({**store.import_candidate(run_id, cand, submitted_by),
                         "url": cand["url"], "channel_id": cand["channel_id"],
                         "title": cand.get("title","unknown")})
    return {"run_ids": run_ids, "imported": imported,
            "new_candidates": sum(1 for i in imported
                                  if i["dedup_status"] == "new"),
            "duplicates_linked": sum(1 for i in imported
                                     if i["dedup_status"] != "new"),
            "stats": store.stats()}

def production_candidate_stats(batch_path=None):
    """Stats after importing the recorded real-search batch into a
    fresh registry.  Authorized/verified/trainable/real points stay
    0 until authorization + native-speaker verification exist."""
    if batch_path is None:
        batch_path = (pathlib.Path(__file__).resolve().parents[1]
                      / "data" / "real_search_batch_2026-12-14.json")
    batch = json.loads(pathlib.Path(batch_path).read_text(encoding="utf-8"))
    store = SearchStore()
    result = import_search_batch(store, batch)
    return {**result["stats"],
            "batch_candidates": len(batch.get("candidates", [])),
            "batch_search_runs": len(batch.get("search_runs", []))}


def combined_production_stats():
    """Production stats over BOTH recorded real batches (S05-B 20 +
    S05-B2 verification 2 = 22 gate-A candidates).  Authorized /
    verified / trainable / real dialect points remain 0; browser
    login-takeover has produced no real records yet (BLOCKED)."""
    base = pathlib.Path(__file__).resolve().parents[1] / "data"
    store = SearchStore()
    total_candidates = total_runs = 0
    for name in ("real_search_batch_2026-12-14.json",
                 "verification_batch_2026-12-14.json"):
        batch = json.loads((base / name).read_text(encoding="utf-8"))
        import_search_batch(store, batch)
        total_candidates += len(batch.get("candidates", []))
        total_runs += len(batch.get("search_runs", []))
    return {**store.stats(), "batch_candidates": total_candidates,
            "batch_search_runs": total_runs,
            "browser_takeover_real_records": 0,
            "browser_takeover_status":
                "BLOCKED_AWAITING_USER_LOGIN_AND_LIVE_BROWSER"}
