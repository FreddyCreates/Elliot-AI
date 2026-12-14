globalThis.ElliotMobileRuntime=(()=>{
const mobile=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
const marker='elliot.inference.active.v1',lock='elliot.local.subagent.v1',consent=new Set();let recovered=false;
try{recovered=!!sessionStorage.getItem(marker)||new URLSearchParams(location.search).get('safe')==='1';sessionStorage.removeItem(marker);if(recovered)localStorage.setItem('elliot.model.v1','smol135')}catch{}
function begin(id){if(mobile&&id!=='smol135'&&!consent.has(id)){if(!confirm('This model may exceed mobile browser memory. Continue? SmolLM2 135M is the lightweight option.'))throw Error('Model load cancelled');consent.add(id)}try{sessionStorage.setItem(marker,id)}catch{}}
function end(){try{sessionStorage.removeItem(marker)}catch{}}
function guard(fn){if(!navigator.locks)return fn();return navigator.locks.request(lock,{ifAvailable:true},l=>{if(!l)throw Error('Another local agent is using the model runtime');return fn()})}
return Object.freeze({mobile,recovered,begin,end,guard,limit:n=>mobile?Math.min(n,128):n,messages:rows=>mobile?rows.slice(-7).map(m=>({...m,content:typeof m.content==='string'?m.content.slice(0,m.role==='system'?3000:1200):m.content})):rows});
})();