(()=>{'use strict';
const $=id=>document.getElementById(id), status=$('offline-state');
let installEvent;
function show(s){status.textContent=s}
function current(){const id=window.elliotBrowser.selected();let prepared=false;try{prepared=localStorage.getItem('elliot.offline.'+id)==='1'}catch{}show((navigator.onLine?'Online':'Offline')+' · '+(navigator.serviceWorker?.controller?'App shell cached':'App shell not controlled')+' · '+(prepared?'Model previously loaded; cache may be evicted':'Selected model not prepared'))}
async function setup(){if(!('serviceWorker' in navigator))throw Error('Offline installation unavailable in this browser');await navigator.serviceWorker.register('/sw.js',{scope:'/'});await navigator.serviceWorker.ready;if(!navigator.serviceWorker.controller){await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('Reload Elliot once to activate offline mode')),10000);navigator.serviceWorker.addEventListener('controllerchange',()=>{clearTimeout(timer);resolve()},{once:true});if(navigator.serviceWorker.controller){clearTimeout(timer);resolve()}})}}
setup().then(current).catch(e=>show(e.message));
window.addEventListener('online',current);window.addEventListener('offline',current);
$('local-model').addEventListener('change',current);
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();installEvent=e});
$('offline-install').onclick=async()=>{if(installEvent){await installEvent.prompt();installEvent=null}else show('Use browser menu → Install app, or Safari Share → Add to Home Screen. Installation availability varies.')};
$('offline-prepare').onclick=async()=>{const b=$('offline-prepare');b.disabled=true;try{await setup();if(navigator.storage?.persist)await navigator.storage.persist().catch(()=>false);const id=window.elliotBrowser.selected();show('Loading selected model and runtime…');await window.elliotBrowser.warmup();if(id!==window.elliotBrowser.selected())throw Error('Selection changed');localStorage.setItem('elliot.offline.'+id,'1');show('Model loaded. Disconnect internet and reopen Elliot to verify offline generation. Cache can be evicted by the browser.')}catch(e){show(e.message||String(e))}finally{b.disabled=false}};
})();