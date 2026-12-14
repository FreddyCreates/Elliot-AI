(()=>{
"use strict";
const J=window.ElliotJobs,dialog=$('subagent-sheet'),list=$('subagent-list'),form=$('delegate-form'),draft=$('delegate-preview');
let pending=null,tab='activity';
const api=window.elliotBrowser;
const button=(label,fn,cls='secondary')=>{const b=el('button',label,cls);b.type='button';b.onclick=fn;return b};
const say=t=>$('delegate-status').textContent=t;
async function profiles(){return api.request('/api/agents','GET')}
function refresh(){const rows=J.all(),active=rows.filter(j=>['queued','running'].includes(j.state));$('subagent-count').textContent=String(active.length);$('subagent-count').hidden=!active.length;$('subagent-summary').textContent=active.length?active.length+' active · '+rows.filter(j=>j.state==='completed').length+' delivered':rows.filter(j=>j.state==='completed').length+' delivered';list.replaceChildren();
 const visible=rows.filter(j=>tab==='activity'||j.state==='completed');
 if(!visible.length)list.append(el('p',tab==='activity'?'No delegated work yet. Give a specialist a task below.':'Finished results will appear here.','muted'));
 for(const j of visible){const card=el('article',undefined,'job-card'),head=el('div',undefined,'job-head');head.append(el('span',j.agent_name.charAt(0),'job-avatar'));const name=el('div');name.append(el('strong',j.agent_name),el('small',j.kind==='analysis'?'Local inference':'Reviewed tool planning'));head.append(name,el('span',j.state,'job-state '+j.state));card.append(head,el('p',j.objective),el('small',j.progress||''));if(j.state==='running')card.append(el('div',undefined,'job-progress'));if(j.error)card.append(el('p',j.error,'muted'));if(j.text){const d=el('details');d.append(el('summary','View delivery'),el('pre',j.text));card.append(d)}
 const actions=el('div',undefined,'workspace-actions');
 if(J.owns(j.id)&&['queued','running'].includes(j.state))actions.append(button('Stop',()=>{try{J.cancel(j.id)}catch(e){say(e.message)}}));
 if(j.state==='completed'){actions.append(button('Open conversation',()=>void run(async()=>{await api.request('/api/deliveries/'+j.id,'POST',{});const row=(await api.request('/api/threads','GET')).find(t=>t.id===j.thread_id);if(!row)throw Error('Original thread missing');threadId=row.id;window.ElliotWorkspace.restore(row);$('messages').replaceChildren();for(const m of await api.request('/api/threads/'+row.id+'/messages','GET'))message(m.role,m.content,m.model,m.agent);$('welcome').hidden=true;dialog.close();screen('chat');await loadThreads()}),'accent-button'));if(j.mission_id)actions.append(button('Review tools',()=>{dialog.close();screen('work');void run(()=>loadTask(j.mission_id))}))}
 if(['completed','failed','cancelled','interrupted'].includes(j.state)&&!J.owns(j.id))actions.append(button('Remove',()=>{if(confirm('Remove this job record? Imported chat messages remain.'))try{J.clear(j.id)}catch(e){say(e.message)}}));
 card.append(actions);list.append(card)}
}
async function open(){dialog.showModal();const select=$('delegate-agent');select.replaceChildren();for(const p of await profiles())select.append(new Option(p.name+' · '+p.role,p.id));refresh()}
$('open-subagents').onclick=()=>void open().catch(e=>say(e.message));$('close-subagents').onclick=()=>dialog.close();
$('subagent-tabs').onclick=e=>{const b=e.target.closest('[data-job-tab]');if(!b)return;tab=b.dataset.jobTab;for(const x of $('subagent-tabs').querySelectorAll('button'))x.setAttribute('aria-pressed',String(x===b));refresh()};
function preview(specs){pending=specs;draft.replaceChildren();for(const s of specs){const row=el('div',undefined,'record');row.append(el('strong',s.agent_name+' · '+s.kind),el('p',s.objective));draft.append(row)}draft.append(button('Authorize '+specs.length+' local job'+(specs.length===1?'':'s'),()=>void launch(),'accent-button'));say('Review the proposed jobs. Tool plans require separate execution approval.')}
async function launch(){if(!pending)return;const specs=pending;pending=null;draft.replaceChildren();try{if(J.active())throw Error('A local batch is already running');if(!key)throw Error('Open workspace first');let t=(await api.request('/api/threads','GET')).find(t=>t.id===threadId);if(!t){t=await api.request('/api/threads','POST',{title:specs[0].objective,...window.ElliotWorkspace.context()});threadId=t.id;await loadThreads()}const history=await api.request('/api/threads/'+t.id+'/messages','GET');const context=JSON.stringify(history.slice(-4).map(m=>({role:m.role,content:m.content.slice(0,700)})));const scope={thread_id:t.id,room_id:t.room_id||null};say('Starting bounded local jobs. You can close this sheet.');void J.launch(specs,await profiles(),scope,api.selected(),api,context).then(()=>say('Batch finished. Check deliveries.')).catch(e=>say(e.message))}catch(e){say(e.message)}}
form.onsubmit=e=>{e.preventDefault();void profiles().then(p=>preview(J.validate([{agent_id:$('delegate-agent').value,objective:$('delegate-objective').value,kind:$('delegate-kind').value}],p))).catch(e=>say(e.message))};
$('delegate-model-plan').onclick=()=>void run(async()=>{say('Selected model is proposing assignments…');try{const specs=await window.ElliotSDK.delegatePlan($('delegate-objective').value);preview(specs)}catch(e){say('No jobs started: '+e.message+'. Choose a specialist directly.')}});
J.subscribe(refresh);refresh();
})();
