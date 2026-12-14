import json,os,math,time
import numpy as np
rng=np.random.default_rng(42)
base=os.path.expanduser("~/workspace/your_files/s09-2-text")
def load(n): return [json.loads(l)["text"] for l in open(f"{base}/hkcancor_{n}.jsonl",encoding="utf-8")]
tr,va,te=load("train"),load("val"),load("test")
chars=sorted(set("".join(tr))); stoi={c:i+1 for i,c in enumerate(chars)}; V=len(chars)+1
CTX,D,H=4,24,64
def samples(texts):
 X=[];Y=[]
 for t in texts:
  ids=[0]*CTX+[stoi.get(c,0) for c in t]
  for i in range(CTX,len(ids)): X.append(ids[i-CTX:i]); Y.append(ids[i])
 return np.array(X,dtype=np.int32),np.array(Y,dtype=np.int32)
Xtr,Ytr=samples(tr); Xva,Yva=samples(va); Xte,Yte=samples(te)
print("vocab",V,"samples",len(Xtr),len(Xva),len(Xte),flush=True)
E=rng.normal(0,.1,(V,D)).astype(np.float32); W1=rng.normal(0,.1,(D,H)).astype(np.float32); b1=np.zeros(H,np.float32)
W2=rng.normal(0,.05,(H,V)).astype(np.float32); b2=np.zeros(V,np.float32)
params=[E,W1,b1,W2,b2]; m=[np.zeros_like(p) for p in params]; v=[np.zeros_like(p) for p in params]
def forward(X):
 emb=E[X].mean(1); h=np.tanh(emb@W1+b1); logits=h@W2+b2; return emb,h,logits
def evaluate(X,Y):
 tot=0;n=0
 for i in range(0,len(X),1024):
  _,_,lo=forward(X[i:i+1024]); lo=lo-lo.max(1,keepdims=True); p=np.exp(lo); p/=p.sum(1,keepdims=True)
  tot+=-np.log(p[np.arange(len(Y[i:i+1024])),Y[i:i+1024]]+1e-9).sum(); n+=len(Y[i:i+1024])
 return math.exp(tot/n),tot/n
print("init val ppl",evaluate(Xva,Yva),"test",evaluate(Xte,Yte),flush=True)
t0=time.time(); step=0
for epoch in range(3):
 idx=rng.permutation(len(Xtr))
 for i in range(0,len(idx),512):
  b=idx[i:i+512]; X,Y=Xtr[b],Ytr[b]; B=len(b)
  emb,h,lo=forward(X); lo2=lo-lo.max(1,keepdims=True); p=np.exp(lo2); p/=p.sum(1,keepdims=True)
  dlo=p; dlo[np.arange(B),Y]-=1; dlo/=B
  gW2=h.T@dlo; gb2=dlo.sum(0); dh=(dlo@W2.T)*(1-h*h); gW1=emb.T@dh; gb1=dh.sum(0); demb=dh@W1.T
  gE=np.zeros_like(E)
  for k in range(CTX): np.add.at(gE,X[:,k],demb/CTX)
  grads=[gE,gW1,gb1,gW2,gb2]; step+=1
  for j in range(len(params)):
   m[j]=.9*m[j]+.1*grads[j]; v[j]=.999*v[j]+.001*grads[j]**2
   params[j]-=0.005*(m[j]/(1-.9**step))/(np.sqrt(v[j]/(1-.999**step))+1e-8)
 print(f"epoch {epoch+1} val {evaluate(Xva,Yva)} elapsed {time.time()-t0:.1f}s",flush=True)
print("final val",evaluate(Xva,Yva),"test",evaluate(Xte,Yte),"time",time.time()-t0)
np.savez_compressed("/tmp/s095/tiny_neural_lm.npz",E=E,W1=W1,b1=b1,W2=W2,b2=b2,chars=np.array(chars))
