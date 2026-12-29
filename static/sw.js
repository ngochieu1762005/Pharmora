const offlineCache='pharmora-offline-v1';
self.addEventListener('install',event=>event.waitUntil(caches.open(offlineCache).then(c=>c.add('/offline.html'))));
self.addEventListener('fetch',event=>{
 const r=event.request;
 if(r.method==='GET'&&r.mode==='navigate'&&['/app','/login','/register','/'].includes(new URL(r.url).pathname)){
   event.respondWith(fetch(r).catch(()=>caches.match('/offline.html')));
 }
});
