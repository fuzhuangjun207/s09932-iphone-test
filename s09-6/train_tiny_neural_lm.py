#!/usr/bin/env python3
"""S09.6 reproducible tiny neural LM. Data: repo-relative ../s09-5/data/.
Run from repo root: python3 s09-6/train_tiny_neural_lm.py
Artifacts: s09-6/artifacts/{tiny_neural_lm.npz,train_log.json}"""
import json, math, time, hashlib, platform, pathlib
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT.parent / "s09-5" / "data"
ART = ROOT / "artifacts"; ART.mkdir(parents=True, exist_ok=True)
SEED, CTX, D, H, EPOCHS, BATCH, LR = 42, 4, 24, 64, 3, 512, 0.005
rng = np.random.default_rng(SEED)
def load(n):
    p = DATA / f"hkcancor_{n}.jsonl"
    return [json.loads(l)["text"] for l in p.read_text(encoding="utf-8").splitlines()], hashlib.sha256(p.read_bytes()).hexdigest()
tr, sha_tr = load("train"); va, sha_va = load("val"); te, sha_te = load("test")
chars = sorted(set("".join(tr))); stoi = {c:i+1 for i,c in enumerate(chars)}; V = len(chars)+1
def samples(texts):
    X=[];Y=[]
    for t in texts:
        ids=[0]*CTX+[stoi.get(c,0) for c in t]  # unknown char -> 0
        for i in range(CTX,len(ids)): X.append(ids[i-CTX:i]); Y.append(ids[i])
    return np.array(X,dtype=np.int32), np.array(Y,dtype=np.int32)
Xtr,Ytr=samples(tr); Xva,Yva=samples(va); Xte,Yte=samples(te)
print("vocab",V,"samples",len(Xtr),len(Xva),len(Xte),flush=True)
E=rng.normal(0,.1,(V,D)).astype(np.float32); W1=rng.normal(0,.1,(D,H)).astype(np.float32); b1=np.zeros(H,np.float32)
W2=rng.normal(0,.05,(H,V)).astype(np.float32); b2=np.zeros(V,np.float32)
params=[E,W1,b1,W2,b2]; m=[np.zeros_like(p) for p in params]; v=[np.zeros_like(p) for p in params]
def forward(X):
    emb=E[X].mean(1); h=np.tanh(emb@W1+b1); return emb,h,h@W2+b2
def evaluate(X,Y):
    tot=0;n=0
    for i in range(0,len(X),1024):
        _,_,lo=forward(X[i:i+1024]); lo=lo-lo.max(1,keepdims=True); p=np.exp(lo); p/=p.sum(1,keepdims=True)
        tot+=-np.log(p[np.arange(len(Y[i:i+1024])),Y[i:i+1024]]+1e-9).sum(); n+=len(Y[i:i+1024])
    return math.exp(tot/n)
log={"seed":SEED,"python":platform.python_version(),"numpy":np.__version__,
 "config":dict(ctx=CTX,emb_dim=D,hidden=H,epochs=EPOCHS,batch=BATCH,lr=LR,vocab=V,optimizer="Adam"),
 "data_sha256":dict(train=sha_tr,val=sha_va,test=sha_te),
 "samples":dict(train=len(Xtr),val=len(Xva),test=len(Xte))}
log["init_val_ppl"]=evaluate(Xva,Yva); log["init_test_ppl"]=evaluate(Xte,Yte)
print("init val ppl",log["init_val_ppl"],"test",log["init_test_ppl"],flush=True)
t0=time.time(); step=0; log["epoch_val_ppl"]=[]
for epoch in range(EPOCHS):
    idx=rng.permutation(len(Xtr))
    for i in range(0,len(idx),BATCH):
        b=idx[i:i+BATCH]; X,Y=Xtr[b],Ytr[b]; B=len(b)
        emb,h,lo=forward(X); lo2=lo-lo.max(1,keepdims=True); p=np.exp(lo2); p/=p.sum(1,keepdims=True)
        dlo=p; dlo[np.arange(B),Y]-=1; dlo/=B
        gW2=h.T@dlo; gb2=dlo.sum(0); dh=(dlo@W2.T)*(1-h*h); gW1=emb.T@dh; gb1=dh.sum(0); demb=dh@W1.T
        gE=np.zeros_like(E)
        for k in range(CTX): np.add.at(gE,X[:,k],demb/CTX)
        grads=[gE,gW1,gb1,gW2,gb2]; step+=1
        for j in range(len(params)):
            m[j]=.9*m[j]+.1*grads[j]; v[j]=.999*v[j]+.001*grads[j]**2
            params[j]-=LR*(m[j]/(1-.9**step))/(np.sqrt(v[j]/(1-.999**step))+1e-8)
    vp=evaluate(Xva,Yva); log["epoch_val_ppl"].append(vp)
    print(f"epoch {epoch+1} val_ppl {vp:.4f} elapsed {time.time()-t0:.1f}s",flush=True)
log["final_val_ppl"]=evaluate(Xva,Yva); log["final_test_ppl"]=evaluate(Xte,Yte); log["train_seconds"]=time.time()-t0
out=ART/"tiny_neural_lm.npz"
np.savez_compressed(out,E=E,W1=W1,b1=b1,W2=W2,b2=b2,chars=np.array(chars))
log["artifact"]="artifacts/tiny_neural_lm.npz"; log["artifact_sha256"]=hashlib.sha256(out.read_bytes()).hexdigest()
(ART/"train_log.json").write_text(json.dumps(log,ensure_ascii=False,indent=2),encoding="utf-8")
print("final val",log["final_val_ppl"],"test",log["final_test_ppl"],"time",log["train_seconds"])
print("artifact sha256",log["artifact_sha256"])
