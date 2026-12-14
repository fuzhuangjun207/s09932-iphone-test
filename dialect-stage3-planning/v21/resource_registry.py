#!/usr/bin/env python3
"""S04 V2.1 internet dialect resource registry (standalone planning module).

Boundaries: discovery records only by default. This module never downloads
platform content, never contacts anyone, never trains. Processing actions
are gated per-resource, per-permission, per-rights-holder. It does NOT
modify schema v7; it uses its own standalone SQLite file for planning.
"""
import hashlib, json, re, sqlite3, sys, unicodedata, uuid, wave, struct
from datetime import date, datetime, timezone
from urllib.parse import urlparse, parse_qsl, urlencode

CHANNELS=[
 ("douyin","抖音","short_video","平台公开搜索/创作者授权入口；不得绕登录/付费/反爬"),
 ("kuaishou","快手","short_video","同上"),
 ("bilibili","B站","video","公开目录/UP主授权；字幕权利单独核"),
 ("wechat_channels","微信视频号","short_video","仅权利人提供或公开授权入口；不绕访问控制"),
 ("xiaohongshu","小红书","short_video","公开搜索/创作者授权"),
 ("local_forum_site","地方论坛/地方网站","web","公开页面登记；转载须追原始权利人"),
 ("podcast_audio","播客及音频平台","audio","RSS/公开目录；主播与嘉宾分别授权"),
 ("local_broadcast_tv","地方广播电视台","broadcast","机构书面授权；节目与嘉宾权利分开"),
 ("university_research","高校/研究机构公开资源","research","公开目录+机构许可证核验"),
 ("government_culture","政府公开文化资料","government","公开资料+使用条款/授权核验"),
 ("rights_holder_provided","权利人授权提供","provided","权利人主动提供并签授权"),
]
PERMISSIONS=["download_save","audio_extract","transcribe_annotate","ai_training",
 "commercial_use","public_display","redistribution"]
HOLDER_ROLES=["creator","speaker","third_party_content","institution"]
STATES=["A_discovered","B_authorized","C_verified","D_trainable"]
# permission -> holder roles that must each grant it (creator != speaker)
REQUIRED_HOLDERS={
 "download_save":["creator"],"audio_extract":["creator"],
 "transcribe_annotate":["creator","speaker"],
 "ai_training":["creator","speaker"],"commercial_use":["creator","speaker"],
 "public_display":["creator","speaker"],"redistribution":["creator","speaker"]}

SCHEMA="""
CREATE TABLE IF NOT EXISTS channel(id TEXT PRIMARY KEY,name TEXT,kind TEXT,access_rule TEXT);
CREATE TABLE IF NOT EXISTS resource(
 id TEXT PRIMARY KEY,url TEXT,normalized_url TEXT UNIQUE,platform TEXT,title TEXT,
 creator_name TEXT,published_at TEXT,content_type TEXT,
 province TEXT,city TEXT,county TEXT,township TEXT,candidate_point TEXT,
 dialect_category TEXT,region_basis TEXT,classification_status TEXT DEFAULT 'unknown',
 content_sha256 TEXT,title_fingerprint TEXT,state TEXT DEFAULT 'A_discovered',
 data_class TEXT DEFAULT 'unknown',created_at TEXT,updated_at TEXT);
CREATE TABLE IF NOT EXISTS rights_holder(
 id TEXT PRIMARY KEY,resource_id TEXT,role TEXT,display_name TEXT,identity_relation TEXT,
 UNIQUE(resource_id,role,display_name));
CREATE TABLE IF NOT EXISTS authorization(
 id TEXT PRIMARY KEY,resource_id TEXT,holder_id TEXT,permission TEXT,
 status TEXT DEFAULT 'unknown',evidence_ref TEXT,valid_from TEXT,valid_to TEXT,
 revoke_condition TEXT,revoked INTEGER DEFAULT 0,created_at TEXT,
 UNIQUE(resource_id,holder_id,permission));
CREATE TABLE IF NOT EXISTS verification(
 id TEXT PRIMARY KEY,resource_id TEXT,verifier_ref TEXT,is_native_speaker INTEGER,
 confirmed_point TEXT,confirmed_category TEXT,ipa_done INTEGER,tone_done INTEGER,
 mandarin_gloss_done INTEGER,verified_at TEXT,notes TEXT);
CREATE TABLE IF NOT EXISTS qc_result(
 id TEXT PRIMARY KEY,resource_id TEXT,sha256 TEXT,duration_s REAL,sample_rate INTEGER,
 clipping_ratio REAL,rms REAL,multi_speaker TEXT,background_music TEXT,noise TEXT,passed INTEGER,created_at TEXT);
CREATE TABLE IF NOT EXISTS duplicate_link(
 id TEXT PRIMARY KEY,resource_id TEXT,duplicate_of TEXT,reason TEXT,created_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log(
 id INTEGER PRIMARY KEY AUTOINCREMENT,resource_id TEXT,action TEXT,actor TEXT,detail TEXT,created_at TEXT);
"""
def now(): return datetime.now(timezone.utc).isoformat()
def normalize_url(url):
    p=urlparse(url.strip()); q=[(k,v) for k,v in parse_qsl(p.query)
        if not k.startswith(("utm_","spm","from","share","ref"))]
    return f"{p.scheme.lower()}://{p.netloc.lower()}{p.path.rstrip('/')}" + (("?"+urlencode(sorted(q))) if q else "")
def fingerprint(title):
    t=unicodedata.normalize("NFKC",title or "").lower()
    t=re.sub(r"[\s\W_]+","",t,flags=re.UNICODE); return hashlib.sha256(t.encode()).hexdigest() if t else None
def strict_date_ok(s):
    if s is None: return True
    try: return date.fromisoformat(s).isoformat()==s and len(s)==10
    except Exception: return False

class Registry:
    def __init__(self,path=":memory:"):
        self.db=sqlite3.connect(path); self.db.row_factory=sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.executemany("INSERT OR IGNORE INTO channel VALUES(?,?,?,?)",CHANNELS); self.db.commit()
    def _audit(self,rid,action,actor,detail=""):
        self.db.execute("INSERT INTO audit_log(resource_id,action,actor,detail,created_at) VALUES(?,?,?,?,?)",
                        (rid,action,actor,detail,now()))
    def channels(self): return [dict(r) for r in self.db.execute("SELECT * FROM channel ORDER BY rowid")]
    def search_plan(self,province="",city="",county="",township="",dialect_keyword=""):
        """Generate lawful discovery queries per channel. Does NOT fetch anything."""
        terms=[x for x in [province,city,county,township,dialect_keyword,"方言"] if x]
        q=" ".join(terms)
        return [{"channel":c[0],"channel_name":c[1],"query":q,"access_rule":c[3],
                 "method":"manual_or_platform_authorized_search_only"} for c in CHANNELS]
    def register_resource(self,url,platform,title="",creator_name="",published_at=None,
        content_type="video",province=None,city=None,county=None,township=None,
        candidate_point=None,dialect_category=None,region_basis=None,content_sha256=None,
        data_class="unknown",actor="operator"):
        if platform not in {c[0] for c in CHANNELS}: raise ValueError(f"unknown channel: {platform}")
        if data_class not in ("real","synthetic","unknown"): raise ValueError("bad data_class")
        nurl=normalize_url(url); fp=fingerprint(title)
        dup=self.db.execute("SELECT id FROM resource WHERE normalized_url=?",(nurl,)).fetchone()
        if dup: return {"id":dup["id"],"duplicate":True,"reason":"normalized_url"}
        rid="res_"+uuid.uuid4().hex[:16]
        # unknown region/category stays unknown; never guessed
        status="candidate" if (candidate_point and region_basis) else "unknown"
        self.db.execute("""INSERT INTO resource(id,url,normalized_url,platform,title,creator_name,
          published_at,content_type,province,city,county,township,candidate_point,dialect_category,
          region_basis,classification_status,content_sha256,title_fingerprint,data_class,created_at,updated_at)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
          (rid,url,nurl,platform,title,creator_name,published_at,content_type,province,city,county,
           township,candidate_point,dialect_category,region_basis,status,content_sha256,fp,data_class,now(),now()))
        # duplicate / repost detection: same file hash or same title fingerprint on another url
        for row in self.db.execute("SELECT id FROM resource WHERE id<>? AND ((content_sha256 IS NOT NULL AND content_sha256=?) OR (title_fingerprint IS NOT NULL AND title_fingerprint=?))",(rid,content_sha256,fp)):
            reason="same_content_sha256" if content_sha256 else "same_title_fingerprint_suspect_repost"
            self.db.execute("INSERT INTO duplicate_link VALUES(?,?,?,?,?)",
                            ("dup_"+uuid.uuid4().hex[:12],rid,row["id"],reason,now()))
        self._audit(rid,"register_discovery",actor,platform); self.db.commit()
        return {"id":rid,"duplicate":False,"state":"A_discovered","classification_status":status}
    def correct_classification(self,rid,candidate_point=None,dialect_category=None,region_basis=None,actor="reviewer"):
        if not region_basis: raise ValueError("manual correction requires region_basis")
        self.db.execute("""UPDATE resource SET candidate_point=?,dialect_category=?,region_basis=?,
          classification_status='manually_corrected',updated_at=? WHERE id=?""",
          (candidate_point,dialect_category,region_basis,now(),rid))
        self._audit(rid,"manual_correction",actor,region_basis); self.db.commit()
    def add_holder(self,rid,role,display_name,identity_relation=""):
        if role not in HOLDER_ROLES: raise ValueError(role)
        hid="holder_"+uuid.uuid4().hex[:12]
        self.db.execute("INSERT OR IGNORE INTO rights_holder VALUES(?,?,?,?,?)",(hid,rid,role,display_name,identity_relation))
        row=self.db.execute("SELECT id FROM rights_holder WHERE resource_id=? AND role=? AND display_name=?",(rid,role,display_name)).fetchone()
        self.db.commit(); return row["id"]
    def grant(self,rid,holder_id,permission,status="granted",evidence_ref=None,valid_from=None,valid_to=None,revoke_condition=None,actor="operator"):
        if permission not in PERMISSIONS: raise ValueError(permission)
        if status=="granted" and not evidence_ref: raise ValueError("granted requires evidence_ref")
        if not strict_date_ok(valid_from) or not strict_date_ok(valid_to): raise ValueError("invalid date")
        self.db.execute("""INSERT INTO authorization(id,resource_id,holder_id,permission,status,evidence_ref,
          valid_from,valid_to,revoke_condition,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(resource_id,holder_id,permission) DO UPDATE SET status=excluded.status,
          evidence_ref=excluded.evidence_ref,valid_from=excluded.valid_from,valid_to=excluded.valid_to,
          revoke_condition=excluded.revoke_condition,revoked=0""",
          ("auth_"+uuid.uuid4().hex[:12],rid,holder_id,permission,status,evidence_ref,valid_from,valid_to,revoke_condition,now()))
        self._audit(rid,"authorization_"+status,actor,permission); self.db.commit()
    def revoke(self,rid,holder_id,permission,actor="operator"):
        self.db.execute("UPDATE authorization SET revoked=1,status='revoked' WHERE resource_id=? AND holder_id=? AND permission=?",(rid,holder_id,permission))
        # revocation downgrades state immediately
        self.db.execute("UPDATE resource SET state='A_discovered',updated_at=? WHERE id=?",(now(),rid))
        self._audit(rid,"authorization_revoked",actor,permission); self.db.commit()
    def gate(self,rid,permission,as_of=None):
        """Return (allowed, reasons). Creator grant never substitutes speaker grant."""
        as_of=as_of or datetime.now(timezone.utc).date().isoformat()
        reasons=[]
        for role in REQUIRED_HOLDERS[permission]:
            rows=self.db.execute("""SELECT a.* FROM authorization a JOIN rights_holder h ON h.id=a.holder_id
              WHERE a.resource_id=? AND h.role=? AND a.permission=?""",(rid,role,permission)).fetchall()
            ok=False
            for a in rows:
                if a["status"]!="granted" or a["revoked"] or not a["evidence_ref"]: continue
                if a["valid_from"] and a["valid_from"]>as_of: continue
                if a["valid_to"] and a["valid_to"]<as_of: continue
                ok=True
            if not ok: reasons.append(f"missing_valid_{role}_grant_for_{permission}")
        # third-party content (bgm/film clips) if present must grant too
        tp=self.db.execute("SELECT id FROM rights_holder WHERE resource_id=? AND role='third_party_content'",(rid,)).fetchall()
        for h in tp:
            a=self.db.execute("SELECT * FROM authorization WHERE resource_id=? AND holder_id=? AND permission=?",(rid,h["id"],permission)).fetchone()
            if not a or a["status"]!="granted" or a["revoked"]:
                reasons.append(f"third_party_content_not_cleared_for_{permission}")
        return (not reasons,reasons)
    def transition(self,rid,target,actor="operator"):
        cur=self.db.execute("SELECT state,data_class FROM resource WHERE id=?",(rid,)).fetchone()
        if not cur: raise ValueError("resource not found")
        if STATES.index(target)!=STATES.index(cur["state"])+1:
            raise ValueError(f"no auto/skip upgrade: {cur['state']} -> {target}")
        if target=="B_authorized":
            ok,reasons=self.gate(rid,"download_save")
            ok2,reasons2=self.gate(rid,"transcribe_annotate")
            if not(ok and ok2): raise PermissionError(";".join(reasons+reasons2))
        if target=="C_verified":
            v=self.db.execute("SELECT * FROM verification WHERE resource_id=? AND is_native_speaker=1",(rid,)).fetchone()
            if not v: raise PermissionError("native-speaker verification required")
        if target=="D_trainable":
            if cur["data_class"]!="real": raise PermissionError("only real-class data can be trainable; synthetic/unknown isolated")
            for p in ("ai_training","transcribe_annotate"):
                ok,reasons=self.gate(rid,p)
                if not ok: raise PermissionError(";".join(reasons))
            v=self.db.execute("SELECT * FROM verification WHERE resource_id=? AND is_native_speaker=1 AND ipa_done=1 AND tone_done=1 AND mandarin_gloss_done=1",(rid,)).fetchone()
            if not v: raise PermissionError("IPA/tone/gloss verification incomplete")
            q=self.db.execute("SELECT * FROM qc_result WHERE resource_id=? AND passed=1",(rid,)).fetchone()
            if not q: raise PermissionError("audio QC not passed")
        self.db.execute("UPDATE resource SET state=?,updated_at=? WHERE id=?",(target,now(),rid))
        self._audit(rid,"transition_"+target,actor); self.db.commit(); return target
    def add_verification(self,rid,verifier_ref,is_native_speaker,confirmed_point=None,confirmed_category=None,
                         ipa_done=False,tone_done=False,mandarin_gloss_done=False,notes=""):
        vid="ver_"+uuid.uuid4().hex[:12]
        self.db.execute("INSERT INTO verification VALUES(?,?,?,?,?,?,?,?,?,?,?)",
          (vid,rid,verifier_ref,1 if is_native_speaker else 0,confirmed_point,confirmed_category,
           1 if ipa_done else 0,1 if tone_done else 0,1 if mandarin_gloss_done else 0,now(),notes))
        self.db.commit(); return vid
    def audio_qc_wav(self,rid,path):
        """Basic QC on an already-authorized local WAV. No downloading here."""
        raw=open(path,"rb").read(); sha=hashlib.sha256(raw).hexdigest()
        with wave.open(path,"rb") as w:
            n,rate,sw,ch=w.getnframes(),w.getframerate(),w.getsampwidth(),w.getnchannels()
            frames=w.readframes(n)
        if sw!=2: raise ValueError("only 16-bit PCM wav supported in basic QC")
        samples=struct.unpack("<%dh"%(len(frames)//2),frames)
        clip=sum(1 for s in samples if abs(s)>=32760)/max(len(samples),1)
        rms=(sum(s*s for s in samples)/max(len(samples),1))**0.5/32768
        passed=clip<0.01 and rms>0.005 and n/rate>=1.0
        self.db.execute("INSERT INTO qc_result VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
          ("qc_"+uuid.uuid4().hex[:12],rid,sha,n/rate,rate,clip,rms,"unknown","unknown","unknown",1 if passed else 0,now()))
        self.db.execute("UPDATE resource SET content_sha256=? WHERE id=?",(sha,rid)); self.db.commit()
        return {"sha256":sha,"duration_s":n/rate,"clipping_ratio":clip,"rms":rms,"passed":passed,
                "multi_speaker":"unknown_requires_human_or_model_check","background_music":"unknown"}
    def stats(self):
        by_state={s:0 for s in STATES}; by_class={"real":0,"synthetic":0,"unknown":0}
        for r in self.db.execute("SELECT state,data_class,COUNT(*) c FROM resource GROUP BY state,data_class"):
            by_state[r["state"]]+=r["c"]; by_class[r["data_class"]]+=r["c"]
        return {"by_state":by_state,"by_data_class":by_class,
                "discovered":by_state["A_discovered"],"authorized":by_state["B_authorized"],
                "verified":by_state["C_verified"],"trainable":by_state["D_trainable"],
                "real_corpus_trainable":self.db.execute("SELECT COUNT(*) c FROM resource WHERE state='D_trainable' AND data_class='real'").fetchone()["c"],
                "note":"discovered/public-video counts are NOT real dialect points or real corpus"}
    def audit_trail(self,rid=None):
        q="SELECT * FROM audit_log"+(" WHERE resource_id=?" if rid else "")+" ORDER BY id"
        return [dict(r) for r in self.db.execute(q,(rid,) if rid else ())]

if __name__=="__main__":
    reg=Registry(sys.argv[1] if len(sys.argv)>1 else ":memory:")
    print(json.dumps({"channels":reg.channels(),"stats":reg.stats()},ensure_ascii=False,indent=2))
