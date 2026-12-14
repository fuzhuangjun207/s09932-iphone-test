#!/usr/bin/env python3
"""S05-A search plan + channel catalog tests (fixtures only)."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _harness import check, expect_raises, finish, file_registry
from discovery import (load_channels, validate_channels, region_nodes,
    validate_hierarchy, load_regions_raw, KEYWORDS, generate_search_plan,
    plan_summary)

def main():
    def t01():
        ch = load_channels(); assert len(ch) == 20, len(ch)
        assert validate_channels() == []
        ids = {c["id"] for c in ch}
        for need in ("douyin","kuaishou","bilibili","wechat_channels",
            "xiaohongshu","local_forums_sites","podcast_platforms",
            "local_broadcast_tv","universities_research","government_culture",
            "authorized_personal","github","x_twitter","reddit",
            "baidu_tieba","search_engines","huggingface_datasets",
            "kaggle_datasets","zenodo","openslr"):
            assert need in ids, need
        return "20 channels complete incl HF separate"
    check("01_channel_catalog_20_complete", t01)

    def t02():
        tasks = generate_search_plan(levels=("province",))
        assert len(tasks) == 34*13*20 == 8840, len(tasks)
        assert len({t["task_id"] for t in tasks}) == len(tasks)
        assert all(t["phase"] == 1 for t in tasks)
        return f"national provincial tasks={len(tasks)}"
    check("02_nationwide_search_plan_generation", t02)

    def t03():
        nodes = region_nodes(); assert validate_hierarchy() == []
        levels = {}
        for n in nodes: levels[n["level"]] = levels.get(n["level"],0)+1
        assert levels == {"province":34,"city":6,"county":12,
                          "township":12,"dialect_point":6}, levels
        raw = load_regions_raw()
        assert raw["coverage"]["nationwide_township_complete"] is False
        return str(levels)
    check("03_region_hierarchy_province_city_county_township", t03)

    def t04():
        assert KEYWORDS == ["方言","土话","乡音","语音调查","方言录音",
            "方言词典","方言故事","地方采访","口述历史","非遗","民歌",
            "语言调查","方言研究"]
        tasks = generate_search_plan(levels=("province",),
            channel_ids=["bilibili"], region_name_contains="江西省",
            combine_pairs=True)
        assert len(tasks) == 13 + 78, len(tasks)
        assert any(t["keywords"] == ["方言","方言录音"] for t in tasks)
        return "13 keywords + pair combinations"
    check("04_keyword_combinations", t04)

    def t05():
        tasks = generate_search_plan(levels=("province",),
            include_jiangxi_sample=True)
        s = plan_summary(tasks)
        assert s["search_tasks_generated"] == 18200, s
        assert s["by_region_level"]["dialect_point"] == 1560
        phases = [t["phase"] for t in tasks]
        assert phases == sorted(phases), "provincial phase first"
        jx = [t for t in tasks if t["region_level"]=="dialect_point"]
        assert all("待人工核验" in t["query_text"] for t in jx)
        return "default plan 18200, Jiangxi sample candidate-only"
    check("05_jiangxi_sample_priority_and_candidate_label", t05)

    def t06():
        tasks = generate_search_plan(levels=("city","county"),
            channel_ids=["github","huggingface_datasets"])
        assert {t["channel_id"] for t in tasks} == {"github","huggingface_datasets"}
        assert {t["region_level"] for t in tasks} == {"city","county"}
        expect_raises(lambda: generate_search_plan(channel_ids=["nope"]),
                      "unknown_channel")
        return "channel/region filters"
    check("06_plan_filters", t06)

    def t07():
        reg = file_registry("plan")
        tasks = generate_search_plan(levels=("province",),
            channel_ids=["douyin"], region_name_contains="江西省")
        assert reg.save_search_plan(tasks) == 13
        assert reg.save_search_plan(tasks) == 0  # idempotent
        reg.record_search(tasks[0]["task_id"], "searcher1",
                          "searched_no_result", "fixture")
        expect_raises(lambda: reg.record_search("missing","s",
                      "searched_no_result"), "search_task_not_found")
        assert reg.stats()["search_tasks_generated"] == 13
        assert reg.stats()["candidate_resource_links"] == 0
        return "search records persisted, tasks != candidates"
    check("07_search_records_persisted_in_sqlite_file", t07)

    def t08():
        for c in load_channels():
            assert "公开可见不等于" in c["public_visibility_note"]
            assert c["official_entry"] and c["source_verification_method"]
        hf = next(c for c in load_channels()
                  if c["id"]=="huggingface_datasets")
        assert "gated" in hf["legal_download_or_license_channel"]
        return "public visibility != download/training rights"
    check("08_public_visibility_not_a_license", t08)
    return finish("search_plan_channels")

if __name__ == "__main__":
    sys.exit(main())
