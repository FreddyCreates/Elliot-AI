globalThis.ElliotMobileRuntime=(()=>{
const mobile=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
const marker='elliot.inference.active.v1',lock='elliot.local.subagent.v1',consent=new Set();let recovered=false,interruptedModel=null;
try{interruptedModel=sessionStorage.getItem(marker);recovered=!!interruptedModel||new URLSearchParams(location.search).get('safe')==='1';sessionStorage.removeItem(marker)}catch{}
let markerOwner=null;
function begin(id,owner='chat'){if(markerOwner!==null)throw Error('Another inference owns the active session');if(mobile&&id!=='smol135'&&!consent.has(id)){if(!confirm('This model may exceed mobile browser memory. Continue? SmolLM2 135M is the lightweight option.'))throw Error('Model load cancelled');consent.add(id)}markerOwner=owner;try{sessionStorage.setItem(marker,id)}catch{}}
function end(owner='chat'){if(markerOwner!==owner)return;markerOwner=null;try{sessionStorage.removeItem(marker)}catch{}}
let lease=null,busy=false,releasePending=false;
function release(){if(busy){releasePending=true;return}if(lease){const finish=lease;lease=null;finish()}}
function canKeep(id){return mobile&&id==='smol135'&&!!navigator.locks&&!document.hidden}
async function guard(fn,keep=()=>false){
 if(busy)throw Error('Another local inference is running');busy=true;releasePending=false;
 const run=async()=>{const value=await fn();return value};
 try{
  if(!navigator.locks||lease)return await run();
  if(!mobile)return await navigator.locks.request(lock,{ifAvailable:true},l=>{if(!l)throw Error('Another local agent is using the model runtime');return run()});
  return await new Promise((resolve,reject)=>{
   navigator.locks.request(lock,{ifAvailable:true},async l=>{
    if(!l){reject(Error('Another local agent is using the model runtime'));return}
    const held=new Promise(done=>{lease=done});
    try{resolve(await run())}catch(e){reject(e)}
    await held;
   }).catch(reject);
  });
 }catch(error){releasePending=true;throw error}
 finally{busy=false;if(releasePending||!keep())release();releasePending=false}
}
return Object.freeze({mobile,recovered,interruptedModel,begin,end,guard,release,canKeep,limit:n=>mobile?Math.min(n,128):n,messages:rows=>mobile?[...rows.filter(m=>m.role==='system').slice(0,1),...rows.filter(m=>m.role!=='system').slice(-6)].map(m=>({...m,content:typeof m.content==='string'?m.content.slice(0,m.role==='system'?3000:1200):m.content})):rows});
})();
