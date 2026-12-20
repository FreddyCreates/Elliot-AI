(()=>{'use strict';
const $=id=>document.getElementById(id),R=globalThis.ElliotModelRegistry,models=globalThis.ELLIOT_MODELS;
const runtime=()=>window.elliotBrowser;
const status=x=>$('library-status').textContent=x;
let busy=false;
async function run(fn){if(busy)return;busy=true;for(const b of document.querySelectorAll('[data-library-action]'))b.disabled=true;try{await fn()}catch(e){status(e.message||String(e))}finally{busy=false;for(const b of document.querySelectorAll('[data-library-action]'))b.disabled=false}}
async function json(url){const r=await fetch(url,{credentials:'omit',signal:AbortSignal.timeout(30000)});if(!r.ok)throw Error('Hub returned HTTP '+r.status);return r.json()}
const repoPattern=/^[-a-zA-Z0-9_.]{1,96}\/[-a-zA-Z0-9_.]{1,96}$/;
const path=id=>{if(!repoPattern.test(id)||id.split('/').some(x=>x==='.'||x==='..'))throw Error('Invalid Hub model ID');return id.split('/').map(encodeURIComponent).join('/')};
function refresh(){for(const id of ['library-model','local-model']){const el=$(id);el.replaceChildren();for(const [key,m] of Object.entries(models))el.append(new Option(m.label+' · '+m.size,key));el.value=runtime().selected()}}
const formats={'model_quantized.onnx':'q8','model_q4.onnx':'q4','model_q4f16.onnx':'q4f16','model_fp16.onnx':'fp16','model.onnx':'fp32'};
async function inspect(id,root){const d=await json('https://huggingface.co/api/models/'+path(id)+'?blobs=true');if(d.private||d.gated||d.pipeline_tag!=='text-generation'||! /^[a-f0-9]{40}$/.test(d.sha||''))throw Error('Only public ungated text-generation repositories with pinned revisions are supported');const files=Array.isArray(d.siblings)?d.siblings:[];const candidates=files.filter(f=>f.rfilename?.startsWith('onnx/')&&Object.hasOwn(formats,f.rfilename.slice(5)));root.replaceChildren();const p=document.createElement('p');p.textContent='Revision '+d.sha.slice(0,12)+' · License '+(d.cardData?.license||'not specified')+' · '+candidates.length+' candidate decoder files';root.append(p);for(const f of candidates){const dtype=formats[f.rfilename.slice(5)],size=Number.isFinite(f.size)?(f.size/1048576).toFixed(0)+' MiB file':'Size not reported';const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent='Add '+dtype.toUpperCase()+' · '+size;b.onclick=()=>run(async()=>{const key=R.add({repo:id,revision:d.sha,dtype,label:id+' '+dtype.toUpperCase(),size});runtime().select(key);refresh();status('Added pinned candidate. Download and test before relying on it.')});root.append(b)}if(!candidates.length)root.append(document.createTextNode('No supported single-file ONNX decoder found. This repository is browse-only.'));const a=document.createElement('a');a.href='https://huggingface.co/'+path(id);a.target='_blank';a.rel='noopener noreferrer';a.textContent='Read model card and license ↗';root.append(a)}
let hubQuery='',hubPage=0,hubAll=true;
async function browse(reset=false){
 if(reset){hubPage=0;$('hub-results').replaceChildren();}
 const q=$('hub-query').value.trim();if(!q&&reset)throw Error('Enter a search term to browse the Hub');
 const all=$('hub-all').checked;
 if(reset){hubQuery=q;hubAll=all}else if(q!==hubQuery||all!==hubAll)throw Error('Search changed; start a new search');
 const params=new URLSearchParams({search:q,limit:'30',skip:String(hubPage*30),sort:'downloads',direction:'-1'});
 if(!all){params.set('author','onnx-community');params.set('pipeline_tag','text-generation')}
 const data=await json('https://huggingface.co/api/models?'+params);
 const rows=Array.isArray(data)?data:[];
 const root=$('hub-results');
 for(const m of rows){
  const id=m.id||m.modelId;if(!repoPattern.test(id||''))continue;
  const row=document.createElement('div');row.className='service-item';
  const name=document.createElement('a');name.href='https://huggingface.co/'+path(id);name.target='_blank';name.rel='noopener noreferrer';name.textContent=id;
  const detail=document.createElement('div');const category=document.createElement('span');
  category.textContent=' · '+(m.pipeline_tag||'unknown task')+' · '+(Number(m.downloads)||0)+' downloads';
  row.append(name,category);
  if(m.pipeline_tag==='text-generation' || (Array.isArray(m.tags)&&m.tags.includes('onnx'))){
   const b=document.createElement('button');b.type='button';b.className='secondary';b.textContent=id+' · Inspect & add ONNX format';
   b.onclick=()=>run(()=>inspect(id,detail));row.append(b,detail)
  }else row.append(document.createTextNode(' · Browse on Hugging Face; requires compatible ONNX files to run locally.'));
  root.append(row)
 }
 hubPage++;
 $('hub-next').hidden=rows.length<30;
 status('Showing '+root.childElementCount+' Hub results. Only inspected compatible formats enter the local dropdown.');
}
$('hub-search').onsubmit=e=>{e.preventDefault();void run(()=>browse(true))};
$('hub-next').onclick=()=>run(()=>browse(false));
$('library-select').onclick=()=>run(async()=>{runtime().select($('library-model').value);refresh();status('Selected '+models[runtime().selected()].label)});
$('library-download').onclick=()=>run(async()=>{runtime().select($('library-model').value);refresh();status('Downloading and generating a test response…');const result=await runtime().benchmark('Say hello in one short sentence.');$('library-evidence').textContent=JSON.stringify(result,null,2);status('Generation succeeded. Test cached files separately.')});
$('library-offline').onclick=()=>run(async()=>{runtime().select($('library-model').value);refresh();status('Restarting worker and requiring cached model files…');const result=await runtime().offlineProbe();$('library-evidence').textContent=JSON.stringify(result,null,2);status('Cache-only model generation succeeded. '+(navigator.onLine?'Disconnect and reload to certify the entire offline application.':'Browser reports offline.'))});
$('library-remove').onclick=()=>run(async()=>{const key=$('library-model').value;if(R.isBuiltIn(key))throw Error('Built-in models cannot be removed');if(runtime().selected()===key)runtime().select('smol135');R.remove(key);refresh();status('Removed library entry. Shared browser cache was not deleted.')});
$('offline-persist').onclick=()=>run(async()=>{const granted=await navigator.storage?.persist?.();status(granted?'Browser granted persistent storage':'Browser did not grant persistent storage; cache may be evicted')});
function offlineStatus(){$('offline-status').textContent=(navigator.onLine?'Online':'Offline')+' · '+(navigator.serviceWorker?.controller?'App shell controlled':'App shell not yet controlled')}
if('serviceWorker'in navigator){navigator.serviceWorker.register('/sw.js',{updateViaCache:'none'}).then(reg=>{const check=()=>{if(reg.waiting)status('Update downloaded. Close other Elliot tabs, then reopen to activate it.');if(reg.installing)reg.installing.addEventListener('statechange',()=>{if(reg.waiting)status('Update downloaded. Close other Elliot tabs, then reopen to activate it.')})};reg.addEventListener('updatefound',check);check();void reg.update().catch(()=>{});return navigator.serviceWorker.ready}).then(offlineStatus).catch(e=>{$('offline-status').textContent='Offline installation failed: '+e.message});navigator.serviceWorker.addEventListener('controllerchange',offlineStatus)}window.addEventListener('online',offlineStatus);window.addEventListener('offline',offlineStatus);refresh();offlineStatus();
})();