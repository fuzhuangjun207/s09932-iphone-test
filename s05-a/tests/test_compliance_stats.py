#!/usr/bin/env python3
"""S05-A compliance rejection, synthetic isolation, stats distinction."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _harness import check, expect_raises, finish, file_registry
from discovery import production_stats
from discovery.compliance import FORBIDDEN_ACCESS_METHODS

def main():
    reg = file_registry("compliance")
    for i, method in enumerate(sorted(FORBIDDEN_ACCESS_METHODS)):
        def make(m=method, i=i):
            def t():
                expect_raises(lambda: reg.register_resource(
                    url=f"https://example.org/bad/{i}", channel_id="douyin",
                    title="非法方式", access_method=m),
                    "forbidden_access_method")
                return m
            return t
        check(f"illegal_access_rejected_{method}", make())

    def t_unknown_method():
        expect_raises(lambda: reg.register_resource(
            url="https://example.org/bad/unknown", channel_id="x_twitter",
            title="未知方式", access_method="magic_scraper"),
            "unknown_access_method_rejected")
        for ch, method in (("x_twitter","manual_public_page_registration"),
                           ("reddit","public_search_entry"),
                           ("baidu_tieba","public_search_entry"),
                           ("search_engines","search_engine_public_query"),
                           ("huggingface_datasets","open_dataset_catalog")):
            reg.register_resource(url=f"https://example.org/ok/{ch}",
                channel_id=ch, title=f"{ch}合法登记", access_method=method)
        return "X/Reddit/Tieba/search/HF lawful registration; illegal rejected"
    check("channel_registration_lawful_vs_illegal", t_unknown_method)

    def t_stats():
        s = production_stats()
        for k in ("search_tasks_generated","candidate_resource_links",
                  "discovered","authorized_resources",
                  "verified_real_dialect_resources","trainable_data",
                  "real_dialect_points","deduped_resource_count",
                  "independent_source_count"):
            assert s[k] == 0, (k, s[k])
        assert all(v == 0 for v in s["candidate_links_by_channel"].values())
        assert len(s["candidate_links_by_channel"]) == 20
        assert s["dialect_point_stats"]["jiangxi_gan_sample"]["candidate_links"] == 0
        return "production all zero, 20-channel breakdown"
    check("production_stats_all_zero_by_channel", t_stats)

    def t_isolation():
        reg2 = file_registry("isolation")
        reg2.register_resource(url="https://example.org/fixture/1",
            channel_id="github", title="夹具", data_origin="synthetic_fixture",
            candidate_province="江西省", candidate_dialect_point="南昌候选点")
        s = reg2.stats()
        assert s["candidate_resource_links"] == 0
        assert s["synthetic_fixture_resources_excluded"] == 1
        assert s["real_dialect_points"] == 0
        assert s["dialect_point_stats"]["by_candidate_dialect_point"] == {}
        return "synthetic fixture never counted as real"
    check("synthetic_real_isolation", t_isolation)

    def t_audit_tamper():
        reg3 = file_registry("audit")
        reg3.register_resource(url="https://example.org/audit/1",
            channel_id="bilibili", title="审计")
        assert reg3.verify_audit_chain()
        reg3.conn.execute("UPDATE audit_log SET detail='{\"tampered\":1}' "
                          "WHERE seq=1")
        reg3.conn.commit()
        assert not reg3.verify_audit_chain()
        return "audit hash chain detects tampering"
    check("audit_chain_tamper_detection", t_audit_tamper)

    def t_schema_file():
        root = pathlib.Path(__file__).parent.parent
        schema = (root/"schema.sql").read_text(encoding="utf-8")
        for tbl in ("channels","search_tasks","resources","resource_speakers",
                    "authorizations","evidence_files","license_checks",
                    "download_records","cross_validations",
                    "cross_validation_items","speech_comparisons",
                    "audit_log"):
            assert f"CREATE TABLE IF NOT EXISTS {tbl}" in schema, tbl
        assert "NOT stage-2 schema v7" in schema
        return "schema.sql standalone, not schema v7"
    check("schema_file_standalone", t_schema_file)
    return finish("compliance_stats")

if __name__ == "__main__":
    sys.exit(main())
