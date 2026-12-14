import csv,json,hashlib,os,collections,re
BASE=os.path.dirname(os.path.abspath(__file__))
RAW=os.path.join(BASE,'raw'); CLEAN=os.path.join(BASE,'clean')
os.makedirs(CLEAN,exist_ok=True)
def dump(name,rows):
 p=os.path.join(CLEAN,name+'.jsonl')
 with open(p,'w',encoding='utf-8') as f:
  for r in rows: f.write(json.dumps(r,ensure_ascii=False)+'\n')
 return p
specs=[('liusinitic_forms.csv','lexibank/liusinitic','CC-BY-4.0',{'Jixi':('hui_jixi','徽语','绩溪'), 'Taiyuan':('jin_taiyuan_liu','晋语','太原'),'Guilin':('pinghua_guilin_guibei','平话(桂北)','桂林')}),
('houchinese_forms.csv','SequenceComparison/houchinese','CC-BY-4.0',{'Shexian':('hui_shexian','徽语','歙县'),'Taiyuan':('jin_taiyuan_hou','晋语','太原')})]
stats={}
allrows={}
for fn,src,lic,mp in specs:
 rows=list(csv.DictReader(open(os.path.join(RAW,fn),encoding='utf-8')))
 for lid,(name,dialect,place) in mp.items():
  out=[];seen=set();dup=0;empty=0
  for r in rows:
   if r['Language_ID']!=lid: continue
   form=(r.get('Form') or '').strip(); chars=(r.get('Chinese_Characters') or r.get('Value') or '').strip()
   if not form or not chars: empty+=1; continue
   key=(chars,form,r.get('Parameter_ID',''))
   if key in seen: dup+=1; continue
   seen.add(key)
   out.append(dict(text=chars,ipa=form,parameter_id=r.get('Parameter_ID',''),dialect=dialect,place=place,source=src,license=lic,source_ref=r.get('Source','')))
  dump(name,out); allrows[name]=out
  stats[name]=dict(rows=len(out),unique_chars=len(set(x['text'] for x in out)),dup_removed=dup,empty=empty)
# wikihan
rows=list(csv.DictReader(open(os.path.join(RAW,'wikihan-ipa.tsv'),encoding='utf-8'),delimiter='\t'))
out=[];seen=set();dup=0
for r in rows:
 j=r['Jin'].strip()
 if j in ('','-'): continue
 key=(r['Character'],j)
 if key in seen: dup+=1;continue
 seen.add(key); out.append(dict(text=r['Character'],ipa=j,parameter_id='',dialect='晋语',place='未标注具体地区(WikiHan Jin列)',source='cmu-llab/wikihan',license='CC0-1.0',source_ref='Wiktionary via WikiHan'))
dump('jin_wikihan_chars',out); allrows['jin_wikihan_chars']=out
stats['jin_wikihan_chars']=dict(rows=len(out),unique_chars=len(set(x['text'] for x in out)),dup_removed=dup,empty=0,total_tsv_rows=len(rows),placeholder_dash=sum(1 for r in rows if r['Jin'].strip()=='-'))
# experiment: cross-place same parameter_id (liusinitic Jixi/Taiyuan/Guilin) + Taiyuan two-source
def by_param(name):
 d=collections.defaultdict(list)
 for x in allrows[name]:
  if x['parameter_id']: d[x['parameter_id']].append(x)
 return d
exp={}
a,b,c=by_param('hui_jixi'),by_param('jin_taiyuan_liu'),by_param('pinghua_guilin_guibei')
common3=sorted(set(a)&set(b)&set(c))
exp['liusinitic_common_parameter_ids']=len(common3)
exp['liusinitic_common_detail']=[dict(parameter_id=k,jixi=[(x['text'],x['ipa']) for x in a[k]],taiyuan=[(x['text'],x['ipa']) for x in b[k]],guilin=[(x['text'],x['ipa']) for x in c[k]]) for k in common3]
exp['multi_form_parameter_ids']={n:sum(1 for v in by_param(n).values() if len(v)>1) for n in allrows}
# Taiyuan two sources: parameter systems differ; compare by text, multi-valued
def by_text(name):
 d=collections.defaultdict(list)
 for x in allrows[name]: d[x['text']].append(x['ipa'])
 return d
t1,t2=by_text('jin_taiyuan_liu'),by_text('jin_taiyuan_hou')
common=sorted(set(t1)&set(t2))
exp['taiyuan_common_texts']=len(common)
exp['taiyuan_ipa_exact_match_texts']=sum(1 for k in common if set(t1[k])&set(t2[k]))
exp['taiyuan_detail']=[dict(text=k,liu_ipa=t1[k],hou_ipa=t2[k],exact=bool(set(t1[k])&set(t2[k]))) for k in common]
p1,p2=by_param('jin_taiyuan_liu'),by_param('jin_taiyuan_hou')
exp['taiyuan_common_parameter_ids']=len(set(p1)&set(p2))
# retrieval: deterministic split, char->ipa exact in train lookup
for name,out in allrows.items():
 train=[x for x in out if int(hashlib.md5((name+x['text']+x['ipa']).encode()).hexdigest(),16)%5!=0]
 test=[x for x in out if int(hashlib.md5((name+x['text']+x['ipa']).encode()).hexdigest(),16)%5==0]
 lookup={}
 for x in train: lookup.setdefault(x['text'],set()).add(x['ipa'])
 hit=sum(1 for x in test if x['ipa'] in lookup.get(x['text'],set()))
 exp[name]=dict(train=len(train),test=len(test),char_lookup_hit=hit,hit_rate=round(hit/len(test),4) if test else None)
json.dump(dict(stats=stats,experiment=exp),open(os.path.join(CLEAN,'qc_experiment.json'),'w',encoding='utf-8'),ensure_ascii=False,indent=2)
print(json.dumps(dict(stats=stats,experiment=exp),ensure_ascii=False,indent=2))
