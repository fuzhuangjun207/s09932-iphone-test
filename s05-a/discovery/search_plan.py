"""Nationwide dialect-resource search-plan generator.

Generates lawful search tasks only: region x keyword x channel with the
channel's official entry and a query text for manual / permitted-API
search. It does not fetch, scrape, or download anything.
Priority: phase 1 provincial (nationwide) + Jiangxi pilot sample,
then city, county, township/dialect-point refinement.
"""
import hashlib, itertools
from .channels import load_channels
from .regions import region_nodes

KEYWORDS = ["方言","土话","乡音","语音调查","方言录音","方言词典","方言故事",
            "地方采访","口述历史","非遗","民歌","语言调查","方言研究"]
PHASE = {"province":1,"city":2,"county":3,"township":4,"dialect_point":4}

def keyword_combinations(keywords=None, combine_pairs=False):
    keywords = list(KEYWORDS if keywords is None else keywords)
    combos = [(k,) for k in keywords]
    if combine_pairs:
        combos += list(itertools.combinations(keywords, 2))
    return combos

def generate_search_plan(levels=("province",), channel_ids=None,
                         keywords=None, combine_pairs=False,
                         region_name_contains=None, max_phase=None,
                         include_jiangxi_sample=False):
    channels = load_channels()
    if channel_ids is not None:
        wanted = set(channel_ids)
        channels = [c for c in channels if c["id"] in wanted]
        missing = wanted - {c["id"] for c in channels}
        if missing:
            raise ValueError(f"unknown_channel:{sorted(missing)}")
    nodes = [n for n in region_nodes() if n["level"] in set(levels)]
    if include_jiangxi_sample:
        seen = {n["id"] for n in nodes}
        for n in region_nodes():
            if n.get("sample") and n["id"] not in seen:
                nodes.append(n); seen.add(n["id"])
    if region_name_contains:
        nodes = [n for n in nodes if region_name_contains in n["path"]]
    if max_phase is not None:
        nodes = [n for n in nodes if PHASE[n["level"]] <= max_phase]
    combos = keyword_combinations(keywords, combine_pairs)
    tasks = []
    for node in nodes:
        for combo in combos:
            query = " ".join([node["path"].replace("/", " ")] + list(combo))
            if node["level"] == "dialect_point":
                query += " " + node.get("candidate_label","")
            for ch in channels:
                raw = "|".join([node["id"], "+".join(combo), ch["id"]])
                tasks.append({
                    "task_id": "st-" + hashlib.sha256(raw.encode()).hexdigest()[:20],
                    "region_id": node["id"], "region_path": node["path"],
                    "region_level": node["level"],
                    "province": node["province"], "city": node["city"],
                    "county": node["county"], "township": node["township"],
                    "keywords": list(combo), "query_text": query,
                    "channel_id": ch["id"],
                    "platform_name": ch["platform_name"],
                    "official_entry": ch["official_entry"],
                    "search_method": ch["public_search_method"],
                    "manual_login_required": ch["manual_login_required"],
                    "phase": PHASE[node["level"]],
                    "priority_score": (5 - PHASE[node["level"]]) * 10
                        + (5 if node.get("sample") else 0),
                    "status": "pending",
                    "note": "搜索任务仅为合法搜索入口与关键词，未执行采集；"
                            "候选链接不等于真实方言数据。",
                })
    tasks.sort(key=lambda t: (t["phase"], -t["priority_score"],
                              t["region_path"], t["channel_id"],
                              "+".join(t["keywords"])))
    return tasks

def plan_summary(tasks):
    by_level, by_channel, by_phase = {}, {}, {}
    for t in tasks:
        by_level[t["region_level"]] = by_level.get(t["region_level"],0)+1
        by_channel[t["channel_id"]] = by_channel.get(t["channel_id"],0)+1
        by_phase[str(t["phase"])] = by_phase.get(str(t["phase"]),0)+1
    return {"search_tasks_generated": len(tasks),
            "by_region_level": by_level, "by_channel": by_channel,
            "by_phase": by_phase,
            "note": "search task count only; not candidate resources, "
                    "not authorized, not verified, not trainable data"}
