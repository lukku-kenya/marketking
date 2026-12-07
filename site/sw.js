const V="mk-v1",SHELL=["/","/manifest.json","/tools/tools.css","/tools/tools.js","/tools/jikuze.html","/tools/academy.html","/tools/qr.html","/tools/poster.html","/tools/lens.html","/assets/icon-192.png"];
self.addEventListener("install",e=>{e.waitUntil(caches.open(V).then(c=>c.addAll(SHELL)).then(()=>self.skipWaiting()))});
self.addEventListener("activate",e=>{e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==V).map(x=>caches.delete(x)))).then(()=>self.clients.claim()))});
self.addEventListener("fetch",e=>{
 const r=e.request,u=new URL(r.url);
 if(r.method!=="GET"||u.origin!==location.origin)return;
 if(u.pathname.startsWith("/api/")||u.pathname.startsWith("/q/")||u.pathname==="/admin")return; // never cache dynamic routes
 if(r.destination==="video"||r.headers.has("range"))return;
 // pages: network first, fall back to cache when offline. Assets: cache first.
 if(r.mode==="navigate"){e.respondWith(fetch(r).then(x=>{const c=x.clone();caches.open(V).then(h=>h.put(r,c));return x}).catch(()=>caches.match(r).then(m=>m||caches.match("/"))));return}
 e.respondWith(caches.match(r).then(m=>m||fetch(r).then(x=>{if(x.ok){const c=x.clone();caches.open(V).then(h=>h.put(r,c))}return x})));
});
