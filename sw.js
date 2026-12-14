// Auto-update SW v80 (S09.9.3.3 independent test build, not formal release): on activate, clear old caches, claim clients, notify pages to auto-refresh once.
// S09.9.3.2: lexical_index.json is network-first with a versioned cache
// (name embeds the expected index SHA256 prefix). It must never be served
// cache-first forever: online requests always revalidate against network,
// the cached copy is only an offline fallback, and dialect-lexical.js still
// SHA256-verifies every copy (network or cache) before use.
const CACHE="ai-translation-shell-v82";
const LEXICAL_CACHE="ai-translation-lexical-5e04c1f2-v1";
const VERSION="82";
self.addEventListener("install",e=>{e.waitUntil(self.skipWaiting())});
self.addEventListener("message",e=>{if(e.data&&e.data.type==="SKIP_WAITING")self.skipWaiting()});
self.addEventListener("activate",e=>{e.waitUntil((async()=>{
  const ks=await caches.keys();
  const keep=new Set([CACHE,LEXICAL_CACHE]);
  const hadOld=ks.some(k=>!keep.has(k));
  await Promise.all(ks.filter(k=>!keep.has(k)).map(k=>caches.delete(k)));
  await self.clients.claim();
  const cs=await self.clients.matchAll({type:"window",includeUncontrolled:true});
  for(const c of cs){
    if(hadOld){try{c.navigate(c.url);continue}catch(err){}}
    c.postMessage({type:"SW_UPDATED",version:VERSION});
  }
})())});
self.addEventListener("fetch",e=>{
 const url=new URL(e.request.url);
 if(e.request.method!=="GET"||url.pathname.includes("/api/"))return;
 if(url.pathname.endsWith("/lexical_index.json")){
   // Network-first: a stale/corrupt cached index can never shadow a fresh
   // one while online. HTTP errors surface as-is (no silent cache mask);
   // only a network failure (offline) falls back to the versioned cache.
   e.respondWith(fetch(e.request,{cache:"reload"}).then(r=>{
     if(r.ok){const cp=r.clone();caches.open(LEXICAL_CACHE).then(c=>c.put(e.request,cp))}
     return r;
   }).catch(()=>caches.open(LEXICAL_CACHE).then(c=>c.match(e.request)).then(h=>h||new Response(JSON.stringify({error:"lexical index unavailable offline and not cached"}),{status:503,headers:{"Content-Type":"application/json"}}))));
   return;
 }
 const code=/\.(?:js|css|html)$/.test(url.pathname)||e.request.mode==="navigate";
 if(code){e.respondWith(fetch(e.request,{cache:"no-cache"}).then(r=>{if(r.ok){const cp=r.clone();caches.open(CACHE).then(c=>c.put(e.request,cp))}return r}).catch(()=>caches.match(e.request).then(h=>h||caches.match("./"))));return}
 e.respondWith(caches.match(e.request).then(h=>h||fetch(e.request).then(r=>{if(r.ok){const cp=r.clone();caches.open(CACHE).then(c=>c.put(e.request,cp))}return r})));
});
