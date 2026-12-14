import json,hashlib,os,collections,sys
BASE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.dirname(BASE)
files=['hui_jixi','hui_shexian','jin_taiyuan_liu','jin_taiyuan_hou','jin_wikihan_chars','pinghua_guilin_guibei']
res={}; errors=[]
for lic in ['liusinitic_LICENSE','houchinese_LICENSE','wikihan_LICENSE']:
 p=os.path.join(ROOT,'s09-8','raw',lic)
 res[lic]=dict(exists=os.path.exists(p),bytes=os.path.getsize(p) if os.path.exists(p) else 0)
 if not res[lic]['exists']: errors.append('missing '+lic)
total=0
for name in files:
 p=os.path.join(ROOT,'s09-8','clean',name+'.jsonl'); raw=open(p,'rb').read()
 rows=[json.loads(l) for l in raw.decode('utf-8').splitlines() if l.strip()]
 total+=len(rows)
 for i,r in enumerate(rows):
  for f in ['text','ipa','dialect','place','source','license']:
   if not str(r.get(f,'')).strip(): errors.append(f'{name}:{i} empty {f}')
 uniq=len(set((r['text'],r['ipa'],r.get('parameter_id','')) for r in rows))
 chars=collections.Counter(r['text'] for r in rows)
 res[name]=dict(rows=len(rows),unique_records=uniq,unique_texts=len(chars),multi_reading_texts=sum(1 for v in chars.values() if v>1),bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),licenses=sorted(set(r['license'] for r in rows)),sources=sorted(set(r['source'] for r in rows)),places=sorted(set(r['place'] for r in rows)))
 if uniq!=len(rows): errors.append(name+' duplicate records')
res['total_rows']=total; res['errors']=errors
out=os.path.join(BASE,'validation_result.json')
json.dump(res,open(out,'w',encoding='utf-8'),ensure_ascii=False,indent=2)
print(json.dumps(res,ensure_ascii=False,indent=2)); sys.exit(1 if errors else 0)
