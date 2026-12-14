#!/usr/bin/env python3
"""S05-A registry, dedup, region, cross-validation tests."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _harness import check, expect_raises, finish, file_registry
from discovery.dedup import normalize_url, title_fingerprint

def main():
    reg = file_registry("registry")
    ids = {}
    def t01():
        for i, ch in enumerate(["douyin","kuaishou","bilibili",
                "wechat_channels","xiaohongshu","github","x_twitter",
                "reddit","baidu_tieba","search_engines",
                "huggingface_datasets"]):
            r = reg.register_resource(
                url=f"https://example.org/{ch}/item{i}", channel_id=ch,
                title=f"候选资源{i}", submitted_by="registrar")
            ids[ch] = r["id"]; assert r["gate_state"] == "A"
        s = reg.stats()
        assert s["candidate_resource_links"] == 11
        assert s["candidate_links_by_channel"]["github"] == 1
        assert s["candidate_links_by_channel"]["x_twitter"] == 1
        assert s["authorized_resources"] == 0 and s["trainable_data"] == 0
        return "multi-channel registration + by-channel stats"
    check("01_multi_channel_registration", t01)

    def t02():
        assert normalize_url("HTTPS://www.Example.org/a/?utm_source=x&b=2&a=1#frag") \
            == "https://example.org/a?a=1&b=2"
        expect_raises(lambda: reg.register_resource(
            url="https://www.example.org/douyin/item0?utm_medium=share",
            channel_id="douyin", title="dup"), "duplicate:normalized_url")
        linked = reg.register_resource(
            url="https://example.org/douyin/item0/", channel_id="douyin",
            title="dup", on_duplicate="link")
        assert linked["duplicate"] and linked["id"] == ids["douyin"]
        return "URL normalization dedup"
    check("02_url_duplicate_detection", t02)

    def t03():
        assert title_fingerprint("南昌 方言故事!") == title_fingerprint("南昌方言故事")
        a = reg.register_resource(url="https://example.org/repost/1",
            channel_id="douyin", title="南昌方言故事", creator_name="甲",
            candidate_province="江西省", candidate_dialect_point="南昌候选点")
        b = reg.register_resource(url="https://example.org/repost/2",
            channel_id="bilibili", title="南昌 方言故事！", creator_name="乙",
            candidate_province="江西省", candidate_dialect_point="南昌候选点")
        ids["repost_a"], ids["repost_b"] = a["id"], b["id"]
        reasons = {d["reason"] for d in reg.duplicate_candidates()}
        assert "same_title_fingerprint_repost_clue" in reasons, reasons
        return "title fingerprint repost clue"
    check("03_title_fingerprint_duplicate_detection", t03)

    def t04():
        xv = reg.create_cross_validation([ids["repost_a"], ids["repost_b"]],
            "content", "南昌方言故事", "registrar", "fixture")
        assert xv["independence"] == "repost_or_same_content_not_independent"
        # S05-A.2: claimed creators are pending verification, so the
        # single repost group is 0 *confirmed* independent sources.
        assert xv["independent_source_count"] == 0
        assert xv["source_analysis"]["claimed_identity_group_count"] == 1
        expect_raises(lambda: reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_consistent"),
            "cannot_confirm_as_multi_source")
        return "repost claimed = 1 group, 0 confirmed sources"
    check("04_cross_platform_repost_one_independent_source", t04)

    def t05():
        a = reg.register_resource(url="https://example.org/ind/1",
            channel_id="local_broadcast_tv", title="吉安乡音采访甲",
            creator_name="吉安台", candidate_province="江西省",
            candidate_dialect_point="吉安候选点")
        b = reg.register_resource(url="https://example.org/ind/2",
            channel_id="universities_research", title="吉安语音调查乙",
            creator_name="某大学", candidate_province="江西省",
            candidate_dialect_point="吉安候选点")
        # S05-A.2: claimed display names alone are not confirmed
        # independent sources; confirm both identities with bound
        # identity-evidence records first.
        xv_claimed = reg.create_cross_validation([a["id"], b["id"]],
            "dialect_point", "吉安候选点", "registrar")
        assert xv_claimed["independent_source_count"] == 0
        for rid in (a["id"], b["id"]):
            ev = reg.submit_evidence(rid, "creator_identity",
                "registrar", data=f"identity-{rid}".encode())
            reg.review_evidence(ev["id"], "reviewer1", "approved")
            reg.confirm_creator_identity(rid, ev["id"], "reviewer2")
        xv = reg.create_cross_validation([a["id"], b["id"]],
            "dialect_point", "吉安候选点", "registrar")
        assert xv["independence"] == "independent_sources"
        assert xv["independent_source_count"] == 2 and not xv["conflicts"]
        out = reg.review_cross_validation(xv["id"], "reviewer1",
                                          "confirm_consistent", "fixture basis")
        assert out["status"] == "confirmed"
        # S05-A.1: no speech evidence -> metadata only, never
        # speech_verified.
        assert out["conclusion"] == "metadata_consistent", out
        assert out["verification_level"] == "metadata_consistent"
        expect_raises(lambda: reg.review_cross_validation(
            xv["id"], "registrar", "confirm_consistent"), "self_review")
        ids["ind_a"], ids["ind_b"] = a["id"], b["id"]
        return "independent dual-source cross-validation"
    check("05_independent_dual_source_xval_passes", t05)

    def t06():
        a = reg.register_resource(url="https://example.org/conf/1",
            channel_id="douyin", title="冲突样本甲", creator_name="丙",
            candidate_province="江西省", candidate_dialect_point="南昌候选点")
        b = reg.register_resource(url="https://example.org/conf/2",
            channel_id="kuaishou", title="冲突样本乙", creator_name="丁",
            candidate_province="湖南省", candidate_dialect_point="长沙候选点")
        xv = reg.create_cross_validation([a["id"], b["id"]],
            "dialect_point", "冲突点", "registrar")
        assert xv["conflicts"] and xv["conclusion"] == "unknown"
        expect_raises(lambda: reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_consistent"),
            "unresolved_conflicts_keep_unknown")
        out = reg.review_cross_validation(xv["id"], "reviewer1",
                                          "conflict_unresolved")
        assert out["conclusion"] == "unknown" and out["status"] == "pending_review"
        assert reg.get_resource(a["id"])["region_status"] == "candidate"
        return "conflict stays unknown/pending, no auto-confirm"
    check("06_xval_conflict_stays_unknown", t06)

    def t07():
        r = reg.register_resource(url="https://example.org/unknown/1",
            channel_id="search_engines", title="未知地区候选")
        res = reg.get_resource(r["id"])
        assert res["candidate_province"] == "unknown"
        assert res["candidate_dialect_point"] == "unknown"
        assert res["region_status"] == "unknown"
        assert res["speaker_info"] == "unknown"
        expect_raises(lambda: reg.confirm_region(
            r["id"], "reviewer1", "unknown", dialect_point="unknown"),
            "cannot_confirm_unknown")
        return "unknown region preserved, not fabricated"
    check("07_unknown_region_handling", t07)

    def t08():
        r = reg.register_resource(url="https://example.org/sep/1",
            channel_id="douyin", title="创作者说话人分离",
            creator_name="创作者甲", creator_region="广东省",
            candidate_province="江西省", candidate_dialect_point="南昌候选点")
        reg.add_speaker(r["id"], speaker_label="说话人甲",
                        speaker_region="江西省", credibility="candidate",
                        relation_to_creator="interviewee")
        res = reg.get_resource(r["id"])
        assert res["creator_region"] == "广东省"
        assert reg.speakers(r["id"])[0]["speaker_region"] == "江西省"
        types = {c["type"] for c in reg.region_conflicts()
                 if c["resource_id"] == r["id"]}
        assert "creator_region_differs_from_speaker" in types
        return "creator region != speaker region, kept separate"
    check("08_creator_speaker_separation", t08)

    def t09():
        blob = b"fixture-audio-bytes"
        a = reg.register_resource(url="https://example.org/file/1",
            channel_id="github", title="文件甲", file_bytes=blob,
            legal_acquisition_basis="fixture_license")
        b = reg.register_resource(url="https://example.org/file/2",
            channel_id="zenodo", title="文件乙", file_bytes=blob,
            legal_acquisition_basis="fixture_license")
        reasons = {d["reason"] for d in reg.duplicate_candidates()}
        assert "same_file_sha256" in reasons
        expect_raises(lambda: reg.register_resource(
            url="https://example.org/file/3", channel_id="github",
            title="无依据", file_bytes=blob),
            "file_sha256_requires_legal_acquisition_basis")
        return "file SHA256 dedup + legal basis required"
    check("09_file_sha256_dedup", t09)

    def t10():
        s = reg.stats()
        assert s["candidate_resource_links"] > s["deduped_resource_count"]
        assert s["deduped_resource_count"] >= s["independent_source_count"]
        dp = s["dialect_point_stats"]
        assert dp["by_candidate_dialect_point"]["南昌候选点"]["candidate_links"] >= 2
        assert dp["unknown_region_count"] >= 1
        assert dp["jiangxi_gan_sample"]["candidate_links"] >= 4
        assert s["real_dialect_points"] == 0
        assert s["verified_real_dialect_resources"] == 0
        return (f"links={s['candidate_resource_links']} "
                f"deduped={s['deduped_resource_count']} "
                f"independent={s['independent_source_count']}")
    check("10_independent_source_and_dialect_point_stats", t10)

    def t11():
        a = reg.register_resource(url="https://example.org/spk/1",
            channel_id="podcast_platforms", title="说话人跨资源甲",
            candidate_province="江西省")
        b = reg.register_resource(url="https://example.org/spk/2",
            channel_id="local_forums_sites", title="说话人跨资源乙",
            candidate_province="湖南省")
        reg.add_speaker(a["id"], speaker_label="同一说话人",
                        speaker_region="江西省")
        # re-scan via new registration duplicate detection happens at
        # register time; speaker added after, so use xval grouping:
        reg.add_speaker(b["id"], speaker_label="同一说话人",
                        speaker_region="湖南省")
        xv = reg.create_cross_validation([a["id"], b["id"]], "speaker",
                                         "同一说话人", "registrar")
        assert any("speaker_region_conflict" in c for c in xv["conflicts"])
        # S05-A.1: same speaker = one source, and with unknown creator
        # identity it is not a *confirmed* independent source (0).
        assert xv["source_analysis"]["pair_relationship_counts"][
            "same_speaker"] == 1
        assert xv["independent_source_count"] == 0
        return "same speaker linked, unknown identity not confirmed"
    check("11_same_speaker_cross_resource_conflict", t11)
    return finish("registry_dedup_xval")

if __name__ == "__main__":
    sys.exit(main())
