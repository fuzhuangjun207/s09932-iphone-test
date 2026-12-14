#!/usr/bin/env python3
"""S05-B tests: connectors (mock transport), real-batch import,
dedup/idempotence, unknown region, gate blocking, failure recording,
search-record vs candidate separation, same-creator independence.
Fixtures are labelled; the recorded real batch candidates are gate-A
links only and never counted as authorized/verified/trainable."""
import json, os, pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO = ROOT.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(REPO / "s05-a"))
from discovery_search import (CHANNEL_ACCESS, SearchConnector, SearchFailure,
                              SearchStore, import_search_batch,
                              production_candidate_stats)
from discovery.registry import Registry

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

BATCH = json.loads((ROOT/"data"/"real_search_batch_2026-12-14.json")
                   .read_text(encoding="utf-8"))

def t_channels():
    assert len(CHANNEL_ACCESS) >= 15
    for ch in ("douyin","kuaishou","bilibili","wechat_channels",
               "xiaohongshu","baidu_tieba","github","x_twitter","reddit",
               "huggingface_datasets","kaggle_datasets","zenodo","openslr"):
        assert ch in CHANNEL_ACCESS and CHANNEL_ACCESS[ch]["basis"]
    return f"{len(CHANNEL_ACCESS)} channels assessed"
check("01_channel_access_assessment", t_channels)

def mock_transport_factory(payload, status=200):
    return lambda url: (status, payload, {"Retry-After": "60"})

def t_github_connector():
    payload = {"items": [{"html_url": "https://github.com/example/gan-fixture",
        "full_name": "example/gan-fixture", "owner": {"login": "example"},
        "created_at": "2024-01-01", "description": "fixture",
        "license": {"spdx_id": "MIT"}}]}
    out = SearchConnector(mock_transport_factory(payload)).search(
        "github", "赣语 方言 数据集")
    assert out[0]["url"].endswith("gan-fixture") and out[0]["license"] == "MIT"
    return out[0]["url"]
check("02_github_official_api_connector_mock", t_github_connector)

def t_hf_zenodo_connectors():
    hf = SearchConnector(mock_transport_factory(
        [{"id": "example/gan-fixture", "author": "example",
          "cardData": {"license": "cc-by-4.0"}, "gated": False}])).search(
        "huggingface_datasets", "gan")
    assert hf[0]["license"] == "cc-by-4.0"
    ze = SearchConnector(mock_transport_factory(
        {"hits": {"hits": [{"id": 1, "metadata": {"title": "fixture",
          "publication_date": "2024-01-01", "license": {"id": "cc-by-4.0"}},
          "links": {"html": "https://zenodo.org/records/1"}}]}})).search(
        "zenodo", "gan dialect")
    assert ze[0]["url"].endswith("/1")
    return "hf+zenodo parsed"
check("03_hf_zenodo_official_api_connectors_mock", t_hf_zenodo_connectors)

def t_no_api_channels_refused():
    c = SearchConnector(mock_transport_factory({}))
    for ch in ("douyin","kuaishou","wechat_channels","xiaohongshu",
               "x_twitter","baidu_tieba"):
        raises(lambda ch=ch: c.search(ch, "南昌话"),
               "no_lawful_automated_search_api")
    return "manual-only channels refuse automation"
check("04_no_lawful_api_channels_refuse_automation", t_no_api_channels_refused)

def t_rate_limit_failure():
    c = SearchConnector(mock_transport_factory({}, status=429))
    e = raises(lambda: c.search("github", "gan"), "rate_limited_http_429")
    store = SearchStore()
    rid = store.record_run(channel_id="github", query_text="gan",
        interface="GitHub REST API", status="search_failed",
        failure_reason="rate_limited_http_429", retry_after="60")
    assert store.stats()["search_runs_by_status"]["search_failed"] == 1
    return e
check("05_rate_limit_recorded_as_failure", t_rate_limit_failure)

def t_real_batch_import():
    store = SearchStore()
    r = import_search_batch(store, BATCH)
    s = r["stats"]
    assert s["search_runs_executed"] == len(BATCH["search_runs"]) == 15
    assert s["candidate_resource_links"] == len(BATCH["candidates"]) == 20
    assert s["authorized_resources"] == 0
    assert s["verified_real_dialect_resources"] == 0
    assert s["trainable_data"] == 0 and s["real_dialect_points"] == 0
    assert s["confirmed_independent_source_count"] == 0
    return f"runs={s['search_runs_executed']} candidates=20 gateA only"
check("06_real_batch_import_gate_a_only", t_real_batch_import)

def t_idempotent_reimport():
    store = SearchStore()
    import_search_batch(store, BATCH)
    r2 = import_search_batch(store, BATCH)
    assert r2["new_candidates"] == 0
    assert r2["duplicates_linked"] == len(BATCH["candidates"])
    assert r2["stats"]["candidate_resource_links"] == 20
    return "re-import creates no duplicates"
check("07_repeat_search_no_pollution", t_idempotent_reimport)

def t_unknown_region_preserved():
    store = SearchStore()
    r = import_search_batch(store, BATCH)
    unknown = [i for i in r["imported"]
               if "opus/935147215114993666" in i["url"]][0]
    res = store.registry.get_resource(unknown["resource_id"])
    assert res["candidate_province"] == "unknown"
    assert res["region_status"] == "unknown"
    assert res["gate_state"] == "A"
    return "unknown stays unknown"
check("08_unknown_region_preserved", t_unknown_region_preserved)

def t_unauthorized_blocked():
    store = SearchStore()
    r = import_search_batch(store, BATCH)
    rid = r["imported"][0]["resource_id"]
    raises(lambda: store.registry.transition_gate(rid, "B", "tester"))
    raises(lambda: store.registry.assert_training_allowed(rid))
    assert store.registry.get_resource(rid)["gate_state"] == "A"
    return "no B/training without authorization"
check("09_unauthorized_cannot_enter_download_or_training",
      t_unauthorized_blocked)

def t_search_record_separation():
    store = SearchStore()
    import_search_batch(store, BATCH)
    s = store.stats()
    assert s["search_runs_executed"] != s["candidate_resource_links"]
    rows = store.conn.execute(
        "SELECT channel_id,query_text,searched_at,interface,status "
        "FROM search_runs").fetchall()
    assert all(all(row[i] for i in range(5)) for row in rows)
    failed = [r for r in BATCH["search_runs"]
              if r["status"] in ("searched_no_result",
                                 "access_limited_manual_only")]
    assert len(failed) >= 5 and all(r.get("failure_reason") for r in failed)
    return "runs traceable, failures recorded, counts separate"
check("10_search_records_traceable_and_separate",
      t_search_record_separation)

def t_same_creator_not_independent():
    reg = Registry(":memory:")
    for i, ch in enumerate(("bilibili", "douyin")):
        reg.register_resource(
            url=f"https://example.invalid/same-creator/{i}",
            channel_id=ch, title=f"fixture {i}",
            creator_name="同一创作者夹具",
            candidate_province="江西", candidate_city="南昌",
            candidate_dialect_point="南昌话(候选)",
            data_origin="synthetic_fixture", submitted_by="tester")
    analysis = reg.independent_source_analysis(reg._production_resources())
    assert analysis["confirmed_independent_source_count"] == 0
    return "claimed same creator never confirmed independent"
check("11_same_creator_not_independent_source",
      t_same_creator_not_independent)

def t_production_stats():
    s = production_candidate_stats()
    assert s["batch_search_runs"] == 15 and s["batch_candidates"] == 20
    assert s["authorized_resources"] == s["trainable_data"] == 0
    assert s["real_dialect_points"] == 0
    by = s["candidate_links_by_channel"]
    assert by["douyin"] == 2 and by["bilibili"] == 5 and by["github"] == 2
    return json.dumps({k: s[k] for k in
        ("search_runs_executed","candidate_resource_links",
         "authorized_resources","trainable_data")}, ensure_ascii=False)
check("12_production_candidate_stats", t_production_stats)

def main():
    run_id = os.environ.get("S05B_RUN_ID", "standalone")
    commit = os.environ.get("S05B_COMMIT_SHA") or subprocess.run(
        ["git","rev-parse","HEAD"], cwd=str(REPO),
        capture_output=True, text=True).stdout.strip()
    out = {"suite": "s05b_search", "run_id": run_id, "commit_sha": commit,
           "source_tree_hash": os.environ.get("S05B_SOURCE_TREE_HASH"),
           "total": len(RESULTS),
           "passed": sum(1 for r in RESULTS if r["result"]=="PASS"),
           "failed": sum(1 for r in RESULTS if r["result"]=="FAIL"),
           "blocked": 0, "results": RESULTS,
           "production_stats": production_candidate_stats(),
           "note": "real batch = gate-A candidate links only; authorized/"
                   "verified/trainable/real points = 0"}
    dest = os.environ.get("S05B_RESULT_JSON")
    if dest:
        pathlib.Path(dest).write_text(json.dumps(out, ensure_ascii=False,
                                                 indent=2), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("suite","total","passed","failed")},
                     ensure_ascii=False))
    return 0 if out["failed"] == 0 else 1

if __name__ == "__main__":
    sys.exit(main())
