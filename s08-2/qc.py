def eligible(m):
    c=m.get("consent",{});a=m.get("audio",{})
    return bool(c.get("storage") and c.get("training") and m.get("qc_pass")
      and m.get("transcript_status")=="human_verified" and not m.get("withdrawn")
      and not a.get("duplicate"))
def split_of(speaker_id):
    import hashlib;h=int(hashlib.sha256(speaker_id.encode()).hexdigest()[:8],16)%100
    return "test" if h<10 else "dev" if h<20 else "train"
