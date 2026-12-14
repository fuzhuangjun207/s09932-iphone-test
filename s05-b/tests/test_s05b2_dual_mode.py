#!/usr/bin/env python3
"""S05-B2 tests: dual-mode routing, login-takeover handoff (no
credentials ever), captcha/rate-limit pause, persistent task queue
crash recovery, platform-status + verification batch integrity."""
import json, os, pathlib, subprocess, sys, tempfile, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(REPO / "s05-a"))
from discovery_search import (DIRECT, LOGIN_TAKEOVER, TakeoverTicket,
    TaskQueue, SearchStore, import_search_batch, supported_modes, choose_mode)

RESULTS = []
FIX = ROOT / "tests" / "fixtures" / "browser"
def fixture_snapshot(channel, name, url):
    return {"url": url, "title": "fixture",
            "html": (FIX / name).read_text(encoding="utf-8"),
            "source": "fixture"}
SNAP = {
 "kuaishou": fixture_snapshot("kuaishou", "kuaishou_logged_in_search.html",
     "https://www.kuaishou.com/search/video?searchKey=x"),
 "douyin": fixture_snapshot("douyin", "douyin_logged_in_search.html",
     "https://www.douyin.com/search/x"),
 "bilibili": fixture_snapshot("bilibili", "bilibili_logged_in_search.html",
     "https://search.bilibili.com/all?keyword=x"),
}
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

def t_modes():
    for ch in ("douyin", "kuaishou", "bilibili"):
        assert supported_modes(ch) == [DIRECT, LOGIN_TAKEOVER]
        assert choose_mode(ch) == DIRECT
        assert choose_mode(ch, LOGIN_TAKEOVER) == LOGIN_TAKEOVER
    assert choose_mode("wechat_channels") == LOGIN_TAKEOVER
    raises(lambda: choose_mode("github", LOGIN_TAKEOVER), "mode_not_supported")
    return "douyin/kuaishou/bilibili dual-mode"
check("01_dual_mode_routing", t_modes)

def t_takeover_happy():
    t = TakeoverTicket("kuaishou", ["江西方言", "南昌话"])
    assert "不要把密码" in t.user_instructions()["instruction"]
    t.confirm_user_logged_in(snapshot=SNAP["kuaishou"]); t.begin_search()
    out = t.complete([{"url": "https://www.kuaishou.com/short-video/fixture",
                       "title": "fixture"}])
    assert out["state"] == "completed" and out["gate"] == "A"
    return out["ticket_id"]
check("02_login_takeover_handoff_flow", t_takeover_happy)

def t_no_credentials():
    t = TakeoverTicket("douyin", ["南昌话"])
    raises(lambda: t.confirm_user_logged_in({"password": "x"}),
           "forbidden_credential_field")
    raises(lambda: t.confirm_user_logged_in({"cookie": "x"}),
           "forbidden_credential_field")
    raises(lambda: t.confirm_user_logged_in(),
           "login_verification_required")  # user reply alone insufficient
    t.confirm_user_logged_in(snapshot=SNAP["douyin"]); t.begin_search()
    raises(lambda: t.complete([{"url": "https://example.invalid",
                                "token": "x"}]), "forbidden_credential_field")
    return "credentials rejected everywhere"
check("03_takeover_never_collects_credentials", t_no_credentials)

def t_pause_resume():
    t = TakeoverTicket("bilibili", ["江西方言"])
    t.confirm_user_logged_in(snapshot=SNAP["bilibili"]); t.begin_search()
    assert t.pause("captcha") == "paused_captcha"
    assert t.begin_search() == "searching_in_session"
    assert t.pause("rate_limit") == "paused_rate_limit"
    return "captcha/rate-limit pause, no bypass"
check("04_captcha_rate_limit_pause", t_pause_resume)

def t_expiry():
    t = TakeoverTicket("douyin", ["南昌话"], ttl_seconds=-1)
    raises(lambda: t.confirm_user_logged_in(), "expired")
    assert t.state == "expired"
    return "expired ticket needs re-login"
check("05_takeover_expiry", t_expiry)

def t_queue_idempotent():
    q = TaskQueue()
    a = q.enqueue("douyin", "南昌话", DIRECT)
    b = q.enqueue("douyin", "南昌话", DIRECT)
    assert a["created"] and not b["created"]
    assert a["task_key"] == b["task_key"] and q.stats()["total_tasks"] == 1
    return "deterministic task_key dedup"
check("06_task_enqueue_idempotent", t_queue_idempotent)

def t_takeover_task_parks():
    q = TaskQueue()
    q.enqueue("kuaishou", "江西方言", LOGIN_TAKEOVER)
    claimed = q.claim_next()
    assert claimed["status"] == "awaiting_user_login"
    assert q.stats()["awaiting_user_login"] == 1
    raises(lambda: q.confirm_login_and_resume(claimed["task_key"]),
           "login_verification_required")
    q.bind_takeover_ticket(claimed["task_key"], "takeover-fixture07",
                           "kuaishou", "江西方言", time.time() + 1800)
    assert q.confirm_login_and_resume(
        claimed["task_key"],
        verification={"state": "logged_in_accessible",
                      "source": "fixture"}) == "running"
    q.complete(claimed["task_key"], {"candidates": 0})
    assert q.stats()["completed"] == 1
    return "takeover task parks then resumes"
check("07_takeover_task_park_and_resume", t_takeover_task_parks)

def t_crash_recovery():
    with tempfile.TemporaryDirectory() as td:
        db = str(pathlib.Path(td) / "tasks.db")
        q = TaskQueue(db)
        q.enqueue_batch([{"channel_id": "bilibili", "query": "南昌话"},
                         {"channel_id": "douyin", "query": "泰和方言"},
                         {"channel_id": "github", "query": "赣语"}])
        first = q.claim_next(); q.complete(first["task_key"], {"ok": 1})
        second = q.claim_next()  # worker "crashes" here
        # simulate crash: heartbeat long ago, new process reopens db
        q.conn.execute("UPDATE search_tasks SET heartbeat_at=? WHERE task_key=?",
                       (time.time() - 9999, second["task_key"])); q.conn.commit()
        q2 = TaskQueue(db)
        rec = q2.recover_stale(stale_after_seconds=600)
        assert rec["recovered_to_pending"] == [second["task_key"]]
        assert rec["completed_untouched"] == 1
        assert q2.stats() == {"total_tasks": 3, "pending": 2, "running": 0,
            "awaiting_user_login": 0, "completed": 1, "failed": 0,
            "by_status": {"completed": 1, "pending": 2}}
        again = q2.claim_next()
        assert again["task_key"] != first["task_key"]  # completed never re-run
    return "stale running recovered, completed untouched"
check("08_crash_recovery_persistent", t_crash_recovery)

def t_retry_backoff_exhaust():
    q = TaskQueue()
    q.enqueue("github", "赣语数据集", DIRECT, max_attempts=1)
    c = q.claim_next()
    assert q.fail(c["task_key"], "rate_limited_http_429") == "failed"
    q.enqueue("zenodo", "gan dialect", DIRECT, max_attempts=3)
    c2 = q.claim_next()
    assert q.fail(c2["task_key"], "http_503") == "pending_retry_scheduled"
    row = q.conn.execute("SELECT next_retry_at FROM search_tasks "
                         "WHERE task_key=?", (c2["task_key"],)).fetchone()
    assert row[0] > time.time()
    return "backoff + exhaustion"
check("09_retry_backoff_and_exhaustion", t_retry_backoff_exhaust)

def t_platform_status():
    data = json.loads((ROOT / "data" / "platform_status_2026-12-14.json")
                      .read_text(encoding="utf-8"))
    assert data["counts"]["platforms_assessed"] == 19
    by = {p["channel_id"]: p for p in data["platforms"]}
    assert by["douyin"]["direct_status"] == "verified_found_candidates"
    assert by["kuaishou"]["direct_status"] == "verified_no_relevant_candidate"
    assert by["bilibili"]["direct_status"] == "verified_found_candidates"
    for ch in ("douyin", "kuaishou", "bilibili"):
        assert by[ch]["takeover_status"].startswith("ready_awaiting_user")
    assert data["counts"]["authorized"] == data["counts"]["trainable"] == 0
    return "19 platforms, 3 verified, takeover awaiting user"
check("10_platform_status_integrity", t_platform_status)

def t_verification_batch():
    batch = json.loads((ROOT / "data" / "verification_batch_2026-12-14.json")
                       .read_text(encoding="utf-8"))
    store = SearchStore()
    r = import_search_batch(store, batch)
    s = r["stats"]
    assert s["search_runs_executed"] == 3
    assert s["candidate_resource_links"] == 2
    assert s["authorized_resources"] == s["trainable_data"] == 0
    assert s["real_dialect_points"] == 0
    urls = [i["url"] for i in r["imported"]]
    assert "https://www.douyin.com/video/7690783857637129442" in urls
    assert "https://www.bilibili.com/video/BV14q4y1T7CS" in urls
    return "2 new gate-A candidates, kuaishou no-result recorded"
check("11_verification_batch_import", t_verification_batch)

def t_combined_candidates():
    store = SearchStore()
    for name in ("real_search_batch_2026-12-14.json",
                 "verification_batch_2026-12-14.json"):
        batch = json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))
        import_search_batch(store, batch)
    s = store.stats()
    assert s["candidate_resource_links"] == 22, s
    assert s["search_runs_executed"] == 18
    assert s["authorized_resources"] == s["verified_real_dialect_resources"] == 0
    return "22 candidates total, all gate A"
check("12_combined_candidate_stats", t_combined_candidates)

def main():
    run_id = os.environ.get("S05B_RUN_ID", "standalone")
    commit = os.environ.get("S05B_COMMIT_SHA") or subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=str(REPO),
        capture_output=True, text=True).stdout.strip()
    out = {"suite": "s05b2_dual_mode", "run_id": run_id, "commit_sha": commit,
           "source_tree_hash": os.environ.get("S05B_SOURCE_TREE_HASH"),
           "total": len(RESULTS),
           "passed": sum(1 for r in RESULTS if r["result"] == "PASS"),
           "failed": sum(1 for r in RESULTS if r["result"] == "FAIL"),
           "blocked": 0, "results": RESULTS}
    dest = os.environ.get("S05B2_RESULT_JSON")
    if dest:
        pathlib.Path(dest).write_text(json.dumps(out, ensure_ascii=False,
                                                 indent=2), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("suite", "total", "passed", "failed")},
                     ensure_ascii=False))
    return 0 if out["failed"] == 0 else 1

if __name__ == "__main__":
    sys.exit(main())
