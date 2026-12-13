'use strict';
const $=id=>document.getElementById(id);
let key='', current=null, busy=false, generation=0;
const txt=(id,value)=>{$(id).textContent=String(value??'');};
const show=(id,yes)=>{$(id).hidden=!yes;};
const json=v=>JSON.stringify(v,null,2);
function notice(message,error=false){txt('notice',message);$('notice').classList.toggle('error',error);show('notice',true);}
function clearNotice(){show('notice',false);}
async function api(path,method='GET',body){
  const headers={Authorization:'Bearer '+key};
  if(body!==undefined)headers['Content-Type']='application/json';
  const response=await fetch('api/'+path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store'});
  const data=await response.json();
  if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:json(data.detail||data));
  return data;
}
function element(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function lock(value){busy=value;for(const id of ['new','disconnect'])$(id).disabled=value;document.querySelectorAll('#actions button,#mission-form button,#history button,#connect-form button,#receipt-box button').forEach(e=>e.disabled=value);}
async function perform(fn){if(busy)return;lock(true);clearNotice();try{await fn();}catch(e){notice(e.message,true);}finally{lock(false);}}
async function history(){const missions=await api('missions');$('history').replaceChildren();if(!missions.length)$('history').append(element('p','No missions yet.','muted'));
  for(const m of missions){const b=element('button',m.goal);b.classList.toggle('selected',current?.id===m.id);b.append(element('small',m.state+' / '+m.mode));b.disabled=busy;b.addEventListener('click',()=>perform(async()=>{render(await api('missions/'+m.id));await history();}));$('history').append(b);}}
async function library(){const definitions=await api('workflows');const select=$('saved-workflows');const prior=select.value;select.replaceChildren(element('option','Choose a saved workflow'));select.firstChild.value='';for(const w of definitions){const o=element('option',w.name+' · '+w.graph_digest.slice(0,8));o.value=w.id;select.append(o);}if(definitions.some(w=>w.id===prior))select.value=prior;}
function arrayInput(id){let data;try{data=JSON.parse($(id).value);}catch{throw new Error('Enter valid JSON observations.');}if(!Array.isArray(data)||!data.length||data.some(v=>typeof v!=='number'||!Number.isFinite(v)))throw new Error('Enter a nonempty array of finite numbers.');return data;}
function graphInput(){try{return JSON.parse($('graph').value);}catch{throw new Error('Enter valid workflow JSON.');}}
function renderGraph(target,g,events=[]){const host=$(target);host.replaceChildren();if(!g||!Array.isArray(g.nodes))return;const outputs=new Set(events.filter(e=>e.kind==='tool.result').map(e=>e.payload.node_id));for(const n of g.nodes){const card=element('div',undefined,'graph-node');card.classList.toggle('done',outputs.has(n.id));card.append(element('strong',String(n.id??'node')),element('small',String(n.tool??'tool')));const deps=Object.values(n.arguments||{}).filter(v=>v&&typeof v==='object'&&typeof v.$ref==='string').map(v=>v.$ref);card.append(element('p',deps.length?'Depends on: '+deps.join(', '):'Independent input'));card.append(element('span',outputs.has(n.id)?'COMMITTED':'PENDING','tag'));host.append(card);}}
function modeChanged(){const mode=$('mode').value;show('audit-inputs',mode!=='workflow');show('workflow-inputs',mode==='workflow');txt('mode-hint',mode==='hf'?'Approval sends your inputs and tool outputs to Hugging Face inference, up to six model calls. Provider costs may apply.':mode==='workflow'?'Approved pure-tool DAG. Each dependency wave commits atomically; no model cost.':'Native mode computes statistics, exceedances and a reproducible digest. It does not interpret arbitrary objectives.');}
async function status(){const s=await api('status');txt('hf-state',s.hf.configured?'Configured':'Not set');txt('hf-model',s.hf.model||'Hugging Face');txt('mcp-state',s.mcp.configured?'Configured':'Local stdio');$('tool-list').replaceChildren();for(const t of s.tools){const d=element('div',undefined,'tool');d.append(element('strong',t.name),element('p',t.description));$('tool-list').append(d);}}
function reset(){current=null;show('composer',true);show('detail',false);$('events').replaceChildren();const d=element('div',undefined,'empty');d.append(element('span','◎','orb'),element('p','No mission selected'),element('small','Execution evidence appears here after you create a mission.'));$('events').append(d);}
function action(label,method,body,run=false){const b=element('button',label,run||method==='approve'?'primary':'secondary');b.disabled=busy;b.addEventListener('click',()=>perform(async()=>{const id=current.id;render(await api('missions/'+id+'/'+method,'POST',body));if(run)await runReady(id);await history();}));$('actions').append(b);}
async function runReady(id){const g=generation;while(current?.id===id&&current.state==='ready'&&generation===g){notice('Executing authorized turn '+(current.turns+1)+'…');render(await api('missions/'+id+'/advance','POST'));}if(current?.state==='completed')notice('Mission completed. Evidence saved.');else if(current?.state==='failed')notice('Mission stopped: '+current.final,true);}
function render(m){current=m;show('composer',false);show('detail',true);txt('mission-title',m.spec.goal);txt('mission-id',m.id);txt('mission-state',m.state.replaceAll('_',' ').toUpperCase());txt('turns',m.turns+' / '+m.spec.max_turns+' authorized turns');txt('scope',json(m.spec));show('mission-graph',m.spec.mode==='workflow');renderGraph('mission-graph',m.spec.graph,m.events);$('actions').replaceChildren();
  if(m.state==='awaiting_approval'){action(m.spec.mode==='hf'?'Approve model calls & run':'Approve & run','approve',{spec_sha256:m.spec_sha256},true);action('Cancel','cancel');}
  if(m.state==='ready'){action('Continue execution','advance',undefined,true);action('Cancel','cancel');}
  if(m.state==='running'){const b=element('button','Refresh state','secondary');b.addEventListener('click',()=>perform(async()=>render(await api('missions/'+m.id))));$('actions').append(b);if(m.lease_expired)action('Recover expired turn','recover');}
  if(m.state==='interrupted'){action('Resume within remaining budget','resume',undefined,true);action('Cancel','cancel');}
  show('final-box',!!m.final);txt('final-text',m.final);show('receipt-box',!!m.receipt);txt('receipt-status',m.receipt_valid?'HMAC VERIFIED':'INVALID');txt('receipt',json(m.receipt));
  $('events').replaceChildren();for(const ev of m.events){const row=element('div',undefined,'event');row.append(element('strong',ev.kind.replaceAll('.',' / ')),element('time',ev.created),element('pre',json(ev.payload)));$('events').append(row);}
}
$('connect-form').addEventListener('submit',e=>{e.preventDefault();perform(async()=>{key=$('key').value;try{await status();await history();await library();}catch(err){key='';throw err;}$('key').value='';show('connect',false);show('workspace',true);show('disconnect',true);$('connection-dot').classList.add('online');txt('connection-label','Connected');reset();});});
$('disconnect').addEventListener('click',()=>{generation++;key='';reset();$('history').replaceChildren(element('p','Connect to load history.','muted'));$('connection-dot').classList.remove('online');txt('connection-label','Offline');show('connect',true);show('workspace',false);show('disconnect',false);clearNotice();});
$('new').addEventListener('click',()=>perform(async()=>{reset();if(key)await history();}));
$('mode').addEventListener('change',modeChanged);
$('compose-workflow').addEventListener('click',()=>perform(async()=>{if($('workflow-limit').value==='')throw new Error('Enter a threshold.');const data=await api('workflows/compose/comparison','POST',{baseline:arrayInput('baseline-values'),current:arrayInput('current-values'),limit:Number($('workflow-limit').value)});$('graph').value=json(data.graph);renderGraph('graph-preview',data.graph);notice('Graph composed: '+data.waves.length+' dependency waves. Review before approval.');}));
$('save-workflow').addEventListener('click',()=>perform(async()=>{const name=$('goal').value.trim();if(!name)throw new Error('Enter an objective to name the saved definition.');const w=await api('workflows','POST',{name:name.slice(0,100),graph:graphInput()});await library();$('saved-workflows').value=w.id;notice('Immutable workflow definition saved. No execution authorized.');}));
$('load-workflow').addEventListener('click',()=>perform(async()=>{const id=$('saved-workflows').value;if(!id)throw new Error('Select a saved workflow.');const w=await api('workflows/'+encodeURIComponent(id));$('goal').value=w.name;$('graph').value=json(w.graph);renderGraph('graph-preview',w.graph);notice('Definition loaded. Create and approve a new mission to execute it.');}));
$('graph').addEventListener('change',()=>{try{renderGraph('graph-preview',graphInput());}catch{$('graph-preview').replaceChildren();}});
$('mission-form').addEventListener('submit',e=>{e.preventDefault();perform(async()=>{const mode=$('mode').value;const body={goal:$('goal').value.trim(),mode,values:[],limit:null,evidence:$('evidence').value};if(mode==='workflow')body.graph=graphInput();else{const raw=$('values').value.trim();body.values=raw?arrayInput('values'):[];body.limit=$('limit').value===''?null:Number($('limit').value);}render(await api('missions','POST',body));await history();notice('Mission saved. Review the exact scope before approval.');});});
function download(value,name){const url=URL.createObjectURL(new Blob([json(value)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
$('download').addEventListener('click',()=>{if(current?.receipt)download(current,current.id+'.json');});
$('download-proof').addEventListener('click',()=>perform(async()=>{if(current?.receipt)download(await api('missions/'+current.id+'/proof'),current.id+'.proof.json');}));
$('download-key').addEventListener('click',()=>perform(async()=>download(await api('proof/key'),'elliot-studio-public-key.json')));
modeChanged();
