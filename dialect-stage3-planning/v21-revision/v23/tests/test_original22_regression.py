#!/usr/bin/env python3
"""Original V2.1 22-check regression (V2.2 copy), replayed against the untouched V2.1
module (../../v21/resource_registry.py) with identical assertions.
Only the import path and evidence output path differ, so the V2.1 evidence
files are never overwritten."""
import importlib.util, json, math, os, pathlib, struct, sys, tempfile, wave
_spec = importlib.util.spec_from_file_location(
    "v21_original_registry",
    pathlib.Path(__file__).parent.parent.parent.parent / "v21" / "resource_registry.py")
_mod = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_mod)
Registry, CHANNELS, PERMISSIONS = _mod.Registry, _mod.CHANNELS, _mod.PERMISSIONS
results=[]
def check(name,cond):
    results.append({"name":name,"result":"PASS" if cond else "FAIL"}); assert cond,name
def raises(fn):
    try: fn(); return False
    except Exception: return True

reg=Registry()
check("11 channels",len(reg.channels())==11)
check("search plan 11 lawful queries",len(reg.search_plan("江西","上饶","玉山","","玉山话"))==11)
r=reg.register_resource("https://example.invalid/v/1?utm_source=x","douyin",title="玉山方言测试",creator_name="creatorA")
check("discovery A only",r["state"]=="A_discovered")
check("unknown classification not guessed",r["classification_status"]=="unknown")
dup=reg.register_resource("https://example.invalid/v/1","douyin",title="玉山方言测试")
check("duplicate url detected",dup["duplicate"])
r2=reg.register_resource("https://example.invalid/v/2","bilibili",title="玉山方言测试")
check("repost suspect by title fingerprint",reg.db.execute("SELECT COUNT(*) c FROM duplicate_link").fetchone()["c"]>=1)
rid=r["id"]
creator=reg.add_holder(rid,"creator","creatorA","account owner")
speaker=reg.add_holder(rid,"speaker","speakerB","actual speaker, different person")
check("grant without evidence rejected",raises(lambda:reg.grant(rid,creator,"ai_training")))
for p in PERMISSIONS: reg.grant(rid,creator,p,evidence_ref="evidence://creator/"+p,valid_to="2099-12-31")
ok,reasons=reg.gate(rid,"ai_training")
check("creator grant does NOT substitute speaker",not ok and any("speaker" in x for x in reasons))
check("cannot jump A->D",raises(lambda:reg.transition(rid,"D_trainable")))
check("B blocked without speaker transcribe grant",raises(lambda:reg.transition(rid,"B_authorized")))
for p in PERMISSIONS: reg.grant(rid,speaker,p,evidence_ref="evidence://speaker/"+p,valid_to="2099-12-31")
check("B after creator+speaker grants",reg.transition(rid,"B_authorized")=="B_authorized")
check("C blocked without native verification",raises(lambda:reg.transition(rid,"C_verified")))
reg.add_verification(rid,"verifier-ref",True,"候选点","吴语",ipa_done=True,tone_done=True,mandarin_gloss_done=True)
check("C after native verification",reg.transition(rid,"C_verified")=="C_verified")
check("D blocked: unknown data_class isolated",raises(lambda:reg.transition(rid,"D_trainable")))
# synthetic can never become trainable real corpus
rs=reg.register_resource("https://example.invalid/syn","kuaishou",title="synthetic",data_class="synthetic")
check("synthetic counted separately",reg.stats()["by_data_class"]["synthetic"]==1)
check("real corpus trainable still 0",reg.stats()["real_corpus_trainable"]==0)
# expired grant fails gate
re_=reg.register_resource("https://example.invalid/exp","douyin",title="expired")
c2=reg.add_holder(re_["id"],"creator","c"); s2=reg.add_holder(re_["id"],"speaker","s")
reg.grant(re_["id"],c2,"ai_training",evidence_ref="e",valid_to="2020-01-01")
reg.grant(re_["id"],s2,"ai_training",evidence_ref="e",valid_to="2099-12-31")
check("expired grant fails",not reg.gate(re_["id"],"ai_training")[0])
# third-party bgm blocks
rt=reg.register_resource("https://example.invalid/bgm","bilibili",title="bgm")
ct=reg.add_holder(rt["id"],"creator","c"); st=reg.add_holder(rt["id"],"speaker","s")
reg.add_holder(rt["id"],"third_party_content","bgm-owner","background music")
for h in (ct,st): reg.grant(rt["id"],h,"ai_training",evidence_ref="e",valid_to="2099-12-31")
check("third-party content blocks training",not reg.gate(rt["id"],"ai_training")[0])
# revoke downgrades
reg.revoke(rid,speaker,"ai_training")
check("revoke downgrades to A",reg.db.execute("SELECT state FROM resource WHERE id=?",(rid,)).fetchone()["state"]=="A_discovered")
# audio QC on synthetic wav fixture (not real corpus)
with tempfile.TemporaryDirectory() as td:
    p=os.path.join(td,"tone.wav")
    with wave.open(p,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h",int(8000*math.sin(2*math.pi*440*i/16000))) for i in range(16000)))
    qc=reg.audio_qc_wav(rs["id"],p)
    check("wav QC sha+pass",qc["passed"] and len(qc["sha256"])==64)
check("audit trail recorded",len(reg.audit_trail(rid))>=5)
check("manual correction requires basis",raises(lambda:reg.correct_classification(rid,candidate_point="x")))
out={"total":len(results),"passed":sum(1 for x in results if x["result"]=="PASS"),
     "failed":sum(1 for x in results if x["result"]=="FAIL"),"blocked":0,
     "results":results,"stats":reg.stats(),
     "suite":"original_v21_22_regression","note":"all fixtures synthetic/example.invalid; real discovered/authorized/corpus = 0 in production"}
out["run_id"]=os.environ.get("S04_RUN_ID","standalone"); out["commit_sha"]=os.environ.get("S04_COMMIT_SHA","standalone")
_out=os.environ.get("S04_RESULT_JSON") or str(pathlib.Path(__file__).parent.parent/"evidence"/"test_results_original22.json")
pathlib.Path(_out).write_text(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps(out,ensure_ascii=False,indent=2))
