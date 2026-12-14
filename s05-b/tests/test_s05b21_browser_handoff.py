#!/usr/bin/env python3
"""S05-B2.1 tests: browser handoff adapter layer (fixtures only,
labelled, never real platform data), atomic multi-worker claim,
ticket/task persistence, pause/resume/stop/login-expiry, dedup
ingest at gate A, production ingest rejecting fixture/mock, and
parent work orders marked BLOCKED for real login verification."""
import json, os, pathlib, subprocess, sys, tempfile, threading, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(REPO / "s05-a"))
from discovery_search import (
    DIRECT, LOGIN_TAKEOVER, TaskQueue, SearchStore, BrowserHandoffService,
    FixtureBrowserAdapter, PlaywrightCDPAdapter, BrowserAdapterUnavailable,
    build_parent_browser_work_orders, detect_page_state,
    extract_search_results, search_url, backoff_seconds,
    combined_production_stats)

FIX = ROOT / "tests" / "fixtures" / "browser"
RESULTS = []
def check(name, fn):
    try:
        d = fn(); RESULTS.append({"name": name, "result": "PASS",
                                  "detail": str(d or "")})
        print("PASS", name, d or "")
    except Exception as e:
        RESULTS.append({"name": name, "result": "FAIL",
                        "failure_reason": f"{type(e).__name__}: {e}"})
        print("FAIL", name, e)
def raises(fn, needle=""):
    try: fn()
    except Exception as e:
        assert needle in str(e), f"{needle!r} not in {e}"; return str(e)
    raise AssertionError("expected exception")

def snap(name, url, source="fixture"):
    return {"url": url, "title": "fixture",
            "html": (FIX / name).read_text(encoding="utf-8"),
            "source": source}
DOUYIN = snap("douyin_logged_in_search.html",
              "https://www.douyin.com/search/x")
KUAISHOU = snap("kuaishou_logged_in_search.html",
                "https://www.kuaishou.com/search/video?searchKey=x")
BILI = snap("bilibili_logged_in_search.html",
            "https://search.bilibili.com/all?keyword=x")

def t_detect_logged_in():
    for ch, s in (("douyin", DOUYIN), ("kuaishou", KUAISHOU),
                  ("bilibili", BILI)):
        d = detect_page_state(ch, s)
        assert d["state"] == "logged_in_accessible", d
        assert d["host_ok"] and d["content_link_count"] >= 2
    return "3 fixture platforms logged_in_accessible"
check("01_detect_logged_in_fixtures", t_detect_logged_in)

def t_detect_walls():
    cases = [
        ("douyin", snap("douyin_login_wall.html",
                        "https://www.douyin.com/"), "login_required"),
        ("douyin", snap("captcha.html", "https://www.douyin.com/"),
         "captcha_or_risk"),
        ("kuaishou", snap("rate_limited.html",
                          "https://www.kuaishou.com/"), "rate_limited"),
        ("bilibili", snap("login_expired.html",
                          "https://www.bilibili.com/"), "login_expired"),
        ("bilibili", snap("unknown_page.html",
                          "https://www.bilibili.com/"), "unknown"),
        ("douyin", snap("douyin_logged_in_search.html",
                        "https://example.invalid/search"), "unknown"),
    ]
    for ch, s, want in cases:
        got = detect_page_state(ch, s)["state"]
        assert got == want, (ch, want, got)
    return "login/captcha/rate/expired/unknown/wrong-host fail closed"
check("02_detect_walls_fail_closed", t_detect_walls)

def t_extract_dedup_region():
    out = extract_search_results("douyin", DOUYIN, "南昌话")
    assert len(out) == 2, out  # duplicate + profile/search excluded
    assert out[0]["url"] == \
        "https://www.douyin.com/video/1111111111111111111"
    assert out[0]["candidate_city"] == "南昌"
    assert out[0]["candidate_dialect_point"] == "南昌话(候选)"
    assert out[0]["gate"] == "A"
    assert out[1]["candidate_city"] == "景德镇"
    b = extract_search_results("bilibili", BILI, "赣语")
    assert len(b) == 2 and "BV1fixtureAAA" in b[0]["url"]
    assert "?" not in b[0]["url"]  # tracking params stripped
    k = extract_search_results("kuaishou", KUAISHOU, "江西方言")
    assert len(k) == 2
    assert k[1]["candidate_province"] == "unknown"  # never invented
    return "extract dedup + region clues + unknown preserved"
check("03_extract_dedup_region_clues", t_extract_dedup_region)

def t_secret_rejection_recursive():
    bad = dict(DOUYIN, links=[{"href": "https://www.douyin.com/video/1",
                               "cookie": "x"}])
    raises(lambda: detect_page_state("douyin", bad),
           "forbidden_credential_field")
    raises(lambda: extract_search_results(
        "douyin", {"url": "https://www.douyin.com/", "token": "x"},
        "南昌话"), "forbidden_credential_field")
    return "nested credential fields rejected"
check("04_secret_rejection_recursive", t_secret_rejection_recursive)

def t_work_orders_blocked():
    orders = build_parent_browser_work_orders()
    assert len(orders) == 9
    assert {o["channel_id"] for o in orders} == \
        {"douyin", "kuaishou", "bilibili"}
    assert {o["query"] for o in orders} == {"江西方言", "南昌话", "赣语"}
    for o in orders:
        assert o["status"].startswith("BLOCKED_")
        assert o["real_verification"].startswith("NOT_EXECUTED")
        assert o["entry_url"].startswith("https://www.")
        assert o["search_url"].startswith("https://")
        assert "live_browser" in json.dumps(o, ensure_ascii=False)
    assert search_url("bilibili", "南昌话").startswith(
        "https://search.bilibili.com/all?keyword=")
    return "9 parent work orders BLOCKED awaiting user login"
check("05_parent_work_orders_blocked", t_work_orders_blocked)

def t_fixture_adapter_labelled():
    url = search_url("douyin", "南昌话")
    adapter = FixtureBrowserAdapter(
        {url: (FIX / "douyin_logged_in_search.html")
         .read_text(encoding="utf-8")})
    s = adapter.open_search("douyin", "南昌话")
    assert s["source"] == "fixture"
    assert detect_page_state("douyin", s)["state"] == \
        "logged_in_accessible"
    raises(lambda: adapter.open_entry("kuaishou"),
           "fixture_page_missing")
    return "fixture adapter labelled source=fixture"
check("06_fixture_adapter_labelled", t_fixture_adapter_labelled)

def t_playwright_adapter_blocked_not_fake():
    # No CDP browser is started by this test: adapter must raise
    # BLOCKED-style unavailable, never fabricate a session.
    adapter = PlaywrightCDPAdapter("http://127.0.0.1:9")
    e = raises(lambda: adapter.connect())
    assert "playwright_not_installed" in e or \
        "cdp_connect_failed" in e or "cdp_no_existing" in e, e
    src = (ROOT / "discovery_search" / "browser_handoff.py") \
        .read_text(encoding="utf-8")
    assert "connect_over_cdp" in src
    assert ".cookies(" not in src and "storage_state(" not in src
    return f"CDP adapter unavailable honestly: {e[:80]}"
check("07_playwright_cdp_blocked_not_fake", t_playwright_adapter_blocked_not_fake)

def make_service(db=":memory:"):
    q = TaskQueue(db)
    return q, BrowserHandoffService(q, SearchStore())

def t_service_verify_ingest_fixture():
    q, svc = make_service()
    h = svc.create_handoff("douyin", "南昌话")
    assert h["status"] == "awaiting_user_login"
    # user reply alone / no snapshot cannot ingest
    raises(lambda: svc.ingest(h["ticket_id"], DOUYIN),
           "snapshot_source_not_live_browser")
    v = svc.verify_login(h["ticket_id"], DOUYIN, allow_fixture=True)
    assert v["state"] == "user_logged_in"
    assert q.get_task(h["task_key"])["status"] == "running"
    out = svc.ingest(h["ticket_id"], DOUYIN, allow_fixture=True)
    assert out["state"] == "completed" and out["new_candidates"] == 2
    assert out["is_real_platform_data"] is False  # fixture, not real
    assert out["gate"] == "A"
    stats = svc.store.stats()
    assert stats["candidate_resource_links"] == 2
    assert stats["authorized_resources"] == stats["trainable_data"] == 0
    # completed never re-run / re-created
    again = svc.create_handoff("douyin", "南昌话")
    assert again["status"] == "completed" and not again["created"]
    return "fixture verify+ingest gate A, completed not rerun"
check("08_service_verify_ingest_fixture", t_service_verify_ingest_fixture)

def t_production_rejects_fixture_callback():
    q, svc = make_service()
    h = svc.create_handoff("bilibili", "赣语")
    raises(lambda: svc.ingest_callback(
        {"ticket_id": h["ticket_id"], "channel_id": "bilibili",
         "query": "赣语", "snapshot": BILI}),
        "snapshot_source_not_live_browser")
    raises(lambda: svc.ingest_callback(
        {"ticket_id": h["ticket_id"], "snapshot": BILI,
         "password": "x"}), "forbidden_credential_field")
    assert q.get_task(h["task_key"])["status"] == "awaiting_user_login"
    return "production callback rejects fixture + credentials"
check("09_production_rejects_fixture", t_production_rejects_fixture_callback)

def t_captcha_pause_resume():
    q, svc = make_service()
    h = svc.create_handoff("kuaishou", "江西方言")
    svc.verify_login(h["ticket_id"], KUAISHOU, allow_fixture=True)
    captcha = snap("captcha.html", "https://www.kuaishou.com/")
    out = svc.ingest(h["ticket_id"], captcha, allow_fixture=True)
    assert out["state"] == "paused_captcha" and out["ingested"] == 0
    assert q.get_task(h["task_key"])["status"] == "paused"
    resumed = svc.resume(h["ticket_id"], KUAISHOU, allow_fixture=True)
    assert resumed["state"] == "searching_in_session"
    out2 = svc.ingest(h["ticket_id"], KUAISHOU, allow_fixture=True)
    assert out2["state"] == "completed"
    return "captcha pause -> re-verify resume -> complete"
check("10_captcha_pause_resume", t_captcha_pause_resume)

def t_login_expired_relogin():
    q, svc = make_service()
    h = svc.create_handoff("douyin", "赣语")
    svc.verify_login(h["ticket_id"], DOUYIN, allow_fixture=True)
    expired = snap("login_expired.html", "https://www.douyin.com/")
    out = svc.ingest(h["ticket_id"], expired, allow_fixture=True)
    assert out["state"] == "paused_login_expired"
    assert q.get_task(h["task_key"])["status"] == \
        "awaiting_user_login"
    raises(lambda: svc.resume(h["ticket_id"], DOUYIN,
                              allow_fixture=True), "relogin")
    new = svc.relogin(h["ticket_id"])
    assert new["ticket_id"] != h["ticket_id"]
    assert new["task_key"] == h["task_key"]  # same task preserved
    tickets = q.tickets_for_task(h["task_key"])
    assert len(tickets) == 2
    assert tickets[0]["state"] == "expired"
    assert tickets[0]["superseded_by"] == new["ticket_id"]
    v = svc.verify_login(new["ticket_id"], DOUYIN, allow_fixture=True)
    assert v["state"] == "user_logged_in"
    return "login expiry -> new ticket same task -> re-verify"
check("11_login_expired_relogin", t_login_expired_relogin)

def t_stop_and_dedup_enqueue():
    q, svc = make_service()
    a = svc.create_handoff("bilibili", "南昌话")
    b = svc.create_handoff("bilibili", " 南昌话 ")  # normalized dedup
    assert a["task_key"] == b["task_key"]
    assert a["ticket_id"] == b["ticket_id"] and not b["created"]
    assert q.stats()["total_tasks"] == 1
    assert svc.stop(a["ticket_id"])["state"] == "cancelled"
    assert q.claim_next() is None  # cancelled never claimed
    # same keyword different platform/mode are distinct tasks
    q.enqueue("douyin", "南昌话", DIRECT)
    q.enqueue("douyin", "南昌话", LOGIN_TAKEOVER)
    assert q.stats()["total_tasks"] == 3
    return "stop + normalized dedup + platform/mode separation"
check("12_stop_and_dedup_enqueue", t_stop_and_dedup_enqueue)

def t_ticket_task_persistence_restart():
    with tempfile.TemporaryDirectory() as td:
        db = str(pathlib.Path(td) / "q.db")
        q, svc = make_service(db)
        h = svc.create_handoff("kuaishou", "南昌话")
        svc.verify_login(h["ticket_id"], KUAISHOU, allow_fixture=True)
        svc.pause(h["ticket_id"], "rate_limit")
        q.conn.close()
        q2 = TaskQueue(db)  # simulated process restart
        ticket = q2.get_ticket(h["ticket_id"])
        task = q2.get_task(h["task_key"])
        assert ticket["state"] == "paused_rate_limit"
        assert ticket["verified_at"] is not None
        assert json.loads(ticket["verification_json"])["state"] == \
            "logged_in_accessible"
        assert task["status"] == "paused"
        assert task["takeover_ticket_id"] == h["ticket_id"]
        svc2 = BrowserHandoffService(q2, SearchStore())
        assert svc2.resume(h["ticket_id"], KUAISHOU,
                           allow_fixture=True)["state"] == \
            "searching_in_session"
    return "ticket+task+verification survive restart"
check("13_ticket_task_persistence_restart",
      t_ticket_task_persistence_restart)

def t_atomic_multiworker_claim():
    with tempfile.TemporaryDirectory() as td:
        db = str(pathlib.Path(td) / "q.db")
        seed = TaskQueue(db)
        for i in range(24):
            seed.enqueue("github", f"赣语 fixture {i}", DIRECT)
        seed.conn.close()
        claimed, lock = [], threading.Lock()
        def worker(wid):
            q = TaskQueue(db)
            while True:
                task = q.claim_next(worker_id=f"w{wid}")
                if task is None:
                    break
                with lock:
                    claimed.append((task["task_key"], f"w{wid}"))
            q.conn.close()
        threads = [threading.Thread(target=worker, args=(i,))
                   for i in range(8)]
        for t in threads: t.start()
        for t in threads: t.join(timeout=60)
        keys = [k for k, _ in claimed]
        assert len(keys) == 24 and len(set(keys)) == 24, claimed
        q = TaskQueue(db)
        assert q.stats()["running"] == 24
        owners = {r[0] for r in q.conn.execute(
            "SELECT DISTINCT worker_id FROM search_tasks")}
        assert owners and all(o and o.startswith("w") for o in owners)
    return "8 workers x 24 tasks, zero duplicate claims"
check("14_atomic_multiworker_claim", t_atomic_multiworker_claim)

def t_crash_recovery_backoff():
    assert [backoff_seconds(a) for a in (1, 2, 3, 10)] == \
        [60, 120, 240, 3600]
    with tempfile.TemporaryDirectory() as td:
        db = str(pathlib.Path(td) / "q.db")
        q = TaskQueue(db)
        q.enqueue("github", "赣语 crash", DIRECT, max_attempts=3)
        q.enqueue("zenodo", "gan crash", DIRECT, max_attempts=1)
        now = time.time()
        first = q.claim_next(now=now, worker_id="w1")
        second = q.claim_next(now=now, worker_id="w2")
        for task in (first, second):  # both workers crash
            q.conn.execute(
                "UPDATE search_tasks SET heartbeat_at=? WHERE "
                "task_key=?", (now - 9999, task["task_key"]))
        rec = q.recover_stale(stale_after_seconds=600, now=now)
        assert rec["recovered_to_pending"] == [first["task_key"]]
        assert rec["failed_exhausted"] == [second["task_key"]]
        row = q.get_task(first["task_key"])
        assert row["status"] == "pending" and row["worker_id"] is None
        assert row["next_retry_at"] == now + 60  # exponential backoff
        assert q.claim_next(now=now + 30) is None  # not yet due
        again = q.claim_next(now=now + 61)
        assert again["task_key"] == first["task_key"]
        assert again["attempts"] == 2
        q.complete(again["task_key"], {"ok": 1})
        assert q.recover_stale(now=now + 99999)[
            "completed_untouched"] == 1
        assert q.claim_next(now=now + 99999) is None
    return "crash recovery backoff + exhaustion + completed safe"
check("15_crash_recovery_backoff", t_crash_recovery_backoff)

def t_fail_backoff_progression():
    q = TaskQueue()
    q.enqueue("github", "赣语 retry", DIRECT, max_attempts=5)
    now = time.time()
    delays = []
    for i in range(3):
        task = q.claim_next(now=now)
        assert q.fail(task["task_key"], "http_503", now=now) == \
            "pending_retry_scheduled"
        delays.append(q.get_task(task["task_key"])["next_retry_at"]
                      - now)
        now += delays[-1] + 1
    assert delays == [60, 120, 240], delays
    return "fail retry delays 60/120/240"
check("16_fail_backoff_progression", t_fail_backoff_progression)

def t_ingest_dedup_across_tasks():
    q, svc = make_service()
    for query in ("南昌话", "江西方言"):
        h = svc.create_handoff("douyin", query)
        svc.verify_login(h["ticket_id"], DOUYIN, allow_fixture=True)
        out = svc.ingest(h["ticket_id"], DOUYIN, allow_fixture=True)
    assert out["new_candidates"] == 0
    assert out["duplicates_linked"] == 2
    assert svc.store.stats()["candidate_resource_links"] == 2
    return "same links across keywords deduped in store"
check("17_ingest_dedup_across_tasks", t_ingest_dedup_across_tasks)

def t_handoffs_nine_persisted():
    q, svc = make_service()
    hs = svc.create_handoffs()
    assert len(hs) == 9
    assert q.stats()["awaiting_user_login"] == 9
    assert all(h["work_order"]["status"].startswith("BLOCKED_")
               for h in hs)
    again = svc.create_handoffs()  # idempotent, no duplicates
    assert q.stats()["total_tasks"] == 9
    assert {h["ticket_id"] for h in hs} == \
        {h["ticket_id"] for h in again}
    return "9 handoffs persisted idempotently"
check("18_nine_handoffs_persisted", t_handoffs_nine_persisted)

def t_combined_production_stats_honest():
    s = combined_production_stats()
    assert s["candidate_resource_links"] == 22, s
    assert s["batch_candidates"] == 22 and s["batch_search_runs"] == 18
    assert s["authorized_resources"] == 0
    assert s["verified_real_dialect_resources"] == 0
    assert s["trainable_data"] == 0 and s["real_dialect_points"] == 0
    assert s["browser_takeover_real_records"] == 0
    assert s["browser_takeover_status"].startswith("BLOCKED_")
    return "22 A-grade, authorized/verified/trainable/real=0, takeover BLOCKED"
check("19_combined_production_stats_honest",
      t_combined_production_stats_honest)

def t_status_file_blocked():
    data = json.loads((ROOT / "data" /
                       "browser_handoff_status_2026-12-14.json")
                      .read_text(encoding="utf-8"))
    assert data["real_platform_verification"] == "BLOCKED"
    assert len(data["work_orders"]) == 9
    assert data["production_stats"]["candidate_resource_links"] == 22
    assert data["production_stats"]["authorized_resources"] == 0
    for ch in ("douyin", "kuaishou", "bilibili"):
        assert data["platforms"][ch]["takeover_result"] == "BLOCKED"
    return "status file: 3 platforms BLOCKED, 9 work orders"
check("20_status_file_blocked", t_status_file_blocked)

def main():
    run_id = os.environ.get("S05B_RUN_ID", "standalone")
    commit = os.environ.get("S05B_COMMIT_SHA") or subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=str(REPO),
        capture_output=True, text=True).stdout.strip()
    out = {"suite": "s05b21_browser_handoff", "run_id": run_id,
           "commit_sha": commit,
           "source_tree_hash": os.environ.get("S05B_SOURCE_TREE_HASH"),
           "total": len(RESULTS),
           "passed": sum(1 for r in RESULTS if r["result"] == "PASS"),
           "failed": sum(1 for r in RESULTS if r["result"] == "FAIL"),
           "blocked": 0,
           "real_platform_verification":
               "BLOCKED_AWAITING_USER_LOGIN_AND_LIVE_BROWSER",
           "results": RESULTS}
    dest = os.environ.get("S05B21_RESULT_JSON")
    if dest:
        pathlib.Path(dest).write_text(
            json.dumps(out, ensure_ascii=False, indent=2),
            encoding="utf-8")
    print(json.dumps({k: out[k] for k in
                      ("suite", "total", "passed", "failed")},
                     ensure_ascii=False))
    return 0 if out["failed"] == 0 else 1

if __name__ == "__main__":
    sys.exit(main())
