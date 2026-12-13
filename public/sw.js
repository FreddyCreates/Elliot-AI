/* App-shell cache, versioned separately from Transformers.js model storage. */
const SHELL='elliot-shell-v7', RUNTIME='elliot-runtime-v1';
const ASSETS=['/','/manifest.webmanifest','/assets/styles.css','/assets/elliot-orb.svg','/assets/model-catalog.js','/assets/model-worker.js','/assets/harness.js','/assets/atomic-lab.js','/assets/research-store.js','/assets/browser-store.js','/assets/app.js','/assets/research-ui.js','/assets/offline.js'];
self.addEventListener('install',e=>e.waitUntil(caches.open(SHELL).then(c=>c.addAll(ASSETS)).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil((async()=>{for(const k of await caches.keys())if(k.startsWith('elliot-shell-')&&k!==SHELL)await caches.delete(k);await self.clients.claim()})()));
self.addEventListener('fetch',e=>{
 const r=e.request,u=new URL(r.url);if(r.method!=='GET'||r.headers.has('authorization')||r.headers.has('range'))return;
 if(u.origin===self.location.origin&&ASSETS.includes(u.pathname)&&!u.search){
  e.respondWith((async()=>{const c=await caches.open(SHELL);const hit=await c.match(r);return hit||fetch(r)})());return;
 }
 if(u.origin==='https://cdn.jsdelivr.net'&&/^\/npm\/(?:@huggingface\/transformers|onnxruntime-web)@\d+\.\d+\.\d+/.test(u.pathname)){
  e.respondWith((async()=>{const c=await caches.open(RUNTIME);const hit=await c.match(r);if(hit)return hit;const res=await fetch(r);if(res.ok)try{await c.put(r,res.clone())}catch{}return res})());
 }
});
