"""Region hierarchy: 34 provincial-level units + Jiangxi sample.

Honest scope: this is NOT a complete nationwide township dataset.
Jiangxi city/county/township nodes are a labelled sample for the first
Gan-dialect pilot area; verify against official administrative-division
data before operational use. Dialect points are candidates (unknown).
"""
import json, pathlib
DATA = pathlib.Path(__file__).parent.parent / "data"

def load_regions_raw():
    return json.loads((DATA/"regions.json").read_text(encoding="utf-8"))

def region_nodes():
    raw = load_regions_raw()
    nodes = []
    for p in raw["provinces"]:
        nodes.append({"id": p["id"], "name": p["name"], "level": "province",
                      "parent_id": None, "path": p["name"],
                      "province": p["name"], "city": "unknown",
                      "county": "unknown", "township": "unknown",
                      "sample": p["name"] == "江西省"})
    jx = next(n for n in nodes if n["name"] == "江西省")
    for ci, city in enumerate(raw["jiangxi_sample"]["cities"]):
        cid = f"jx-city-{ci+1:02d}"
        nodes.append({"id": cid, "name": city["name"], "level": "city",
                      "parent_id": jx["id"], "path": f"江西省/{city['name']}",
                      "province": "江西省", "city": city["name"],
                      "county": "unknown", "township": "unknown",
                      "sample": True})
        for ki, county in enumerate(city["counties"]):
            kid = f"{cid}-county-{ki+1:02d}"
            nodes.append({"id": kid, "name": county["name"], "level": "county",
                          "parent_id": cid,
                          "path": f"江西省/{city['name']}/{county['name']}",
                          "province": "江西省", "city": city["name"],
                          "county": county["name"], "township": "unknown",
                          "sample": True})
            for ti, town in enumerate(county["townships"]):
                nodes.append({"id": f"{kid}-town-{ti+1:02d}", "name": town,
                              "level": "township", "parent_id": kid,
                              "path": f"江西省/{city['name']}/{county['name']}/{town}",
                              "province": "江西省", "city": city["name"],
                              "county": county["name"], "township": town,
                              "sample": True})
    for di, dp in enumerate(raw["jiangxi_sample"]["candidate_dialect_points"]):
        nodes.append({"id": f"jx-dialect-{di+1:02d}", "name": dp["name"],
                      "level": "dialect_point", "parent_id": jx["id"],
                      "path": f"江西省/{dp['city']}/{dp['name']}",
                      "province": "江西省", "city": dp["city"],
                      "county": "unknown", "township": "unknown",
                      "candidate_label": dp["candidate_label"],
                      "verification_status": dp["verification_status"],
                      "sample": True})
    return nodes

def validate_hierarchy(nodes=None):
    nodes = region_nodes() if nodes is None else nodes
    errors, by_id = [], {n["id"]: n for n in nodes}
    if len(by_id) != len(nodes):
        errors.append("duplicate_region_id")
    order = {"province":0,"city":1,"county":2,"township":3,"dialect_point":3}
    for n in nodes:
        if n["level"] != "province":
            parent = by_id.get(n["parent_id"])
            if parent is None:
                errors.append(f"missing_parent:{n['id']}")
            elif order[parent["level"]] >= order[n["level"]]:
                errors.append(f"parent_level_not_above:{n['id']}")
    return errors
