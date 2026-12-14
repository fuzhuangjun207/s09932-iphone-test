from qc import eligible,split_of
base={"consent":{"storage":True,"training":True,"commercial":False},"qc_pass":True,"transcript_status":"human_verified","audio":{"duplicate":False}}
assert eligible(base)
assert not eligible({**base,"transcript_status":"pending_human_check"})
assert not eligible({**base,"withdrawn":True})
assert split_of("spk_a")==split_of("spk_a")
print("4/4 PASS")
