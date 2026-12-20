/* One canonical artifact cache, compatible with Transformers.js's default cache.
 * Strict offline probes use its remote URL resolver but never perform network fetches. */
globalThis.ElliotModelCache=(()=>{
const NAME='transformers-cache';
function artifactURL(input,origin){try{const u=new URL(typeof input==='string'||input instanceof URL?input:input.url,origin);if(u.protocol!=='https:'||u.username||u.password||u.hash)return null;if(u.hostname==='huggingface.co'&&/^\/[-\w.]+\/[-\w.]+\/resolve\/[-\w.]+\/.+/.test(u.pathname))return u.href;if(u.hostname==='cdn.jsdelivr.net'&&u.pathname.startsWith('/npm/'))return u.href;return null}catch{return null}}
function create({storage=globalThis.caches,network=globalThis.fetch.bind(globalThis),origin=globalThis.location?.origin,offline=false,onStatus=()=>{}}={}){
 const errors=[];let hits=0,writes=0,networkRequests=0;
 const open=async()=>{try{return storage?await storage.open(NAME):null}catch{return null}};
 async function fetchArtifact(input,init){
  const method=String(init?.method||input?.method||'GET').toUpperCase();const headers=new Headers(init?.headers||input?.headers);const key=method==='GET'&&!headers.has('range')&&!headers.has('authorization')?artifactURL(input,origin):null;
  const cache=key?await open():null;
  if(cache){const saved=await cache.match(key).catch(()=>null);if(saved?.ok){hits++;return saved}}
  if(offline)throw Error('Offline cache miss: '+(key||'unsupported artifact URL'));
  networkRequests++;const response=await network(input,init);
  if(cache&&response.ok&&response.status===200&&response.type!=='opaque'){
   // Consume the download into CacheStorage first, then hand the persisted response to the runtime.
   // No Response.clone(), tee, or simultaneous model/weight buffering on memory-constrained devices.
   try{onStatus('Saving model artifact: '+new URL(key).pathname.split('/').at(-1));await cache.put(key,response);const persisted=await cache.match(key);if(!persisted?.ok)throw Error('Persisted model file could not be reopened');writes++;return persisted}catch(e){errors.push(String(e.message||e));throw Error('Could not persist model artifact; free device storage or choose a smaller model. '+e.message)}
  }
  return response;
 }
 async function flush(){return {hits,writes,network_requests:networkRequests,cache_errors:errors.slice(0,3),offline_only:offline}}
 return Object.freeze({fetch:fetchArtifact,flush});
}
return Object.freeze({create,artifactURL,name:NAME});
})();
