/* Model engineering workspace. All imported tensors stay on device. */
(()=>{
"use strict";
const $=id=>document.getElementById(id),A=globalThis.ElliotAtomic,R=globalThis.ElliotResearch;
let imported=null,last=null,running=false;
const out=(id,v)=>{$(id).textContent=typeof v==='string'?v:JSON.stringify(v,null,2)};
async function action(fn){if(running)return;running=true;$('research-status').textContent='Working locally…';for(const b of document.querySelectorAll('[data-research-action]'))b.disabled=true;try{await fn();$('research-status').textContent='Completed'}catch(e){$('research-status').textContent=e.message||String(e)}finally{running=false;for(const b of document.querySelectorAll('[data-research-action]'))b.disabled=false}}
function download(name,object){const blob=new Blob([JSON.stringify(object,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
async function weightList(){const select=$('weight-library');select.replaceChildren(new Option('Choose stored file',''));for(const key of await R.keys('weights')){const x=await R.get('weights',key);select.append(new Option(x.name+' · '+(x.bytes/1048576).toFixed(1)+' MiB',x.id))}}
async function openWeights(x){imported=x;const t=$('tensor-name');t.replaceChildren();for(const row of x.tensors.filter(r=>r.supported&&r.count>0))t.append(new Option(row.name+' · '+row.dtype+' · '+row.shape.join('×'),row.name));out('tensor-meta',{file:x.name,bytes:x.bytes,total_tensors:x.tensors.length,supported_tensors:t.options.length,note:'Inspection only: imported safetensors are not executable ONNX models.'})}
$('import-weights').onclick=()=>action(async()=>{const file=$('weights-file').files[0];if(!file)throw Error('Select a safetensors file');const x=await R.importWeights(file);await weightList();$('weight-library').value=x.id;await openWeights(await R.get('weights',x.id))});
$('weight-library').onchange=()=>action(async()=>{if($('weight-library').value)await openWeights(await R.get('weights',$('weight-library').value))});
$('remove-weights').onclick=()=>action(async()=>{const id=$('weight-library').value;if(!id)return;if(!confirm('Delete this imported local copy?'))return;await R.remove('weights',id);imported=null;$('tensor-name').replaceChildren();await weightList();out('tensor-meta','Removed local file')});
async function selectedSample(){let v,meta;const offset=Number($('tensor-offset').value||0);if(imported&&$('tensor-name').value){const t=imported.tensors.find(t=>t.name===$('tensor-name').value);const s=await A.sample(imported.file,t,offset);v=s.values;meta={file:imported.name,tensor:t.name,shape:t.shape,source_dtype:s.sourceDtype,source_elements:s.sourceCount,offset:s.start,original_bit_ones:s.bitCounts}}else{v=JSON.parse($('sample-values').value);if(!Array.isArray(v)||v.some(x=>typeof x!=='number'))throw Error('Enter a JSON array of numbers');meta={source:'user-supplied numeric array'}}
 return {v,meta}}
$('quant-run').onclick=()=>action(async()=>{const {v,meta}=await selectedSample();const start=performance.now(),distribution=A.distribution(v),sweep=A.sweep(v,Number($('quant-threshold').value)),elapsed=performance.now()-start;
 const sourceHash=await R.digest(new Float32Array(v).buffer);last=await R.record('quantization',{meta,source_float32_sha256:sourceHash,distribution,sweep,elapsed_ms:elapsed,scope:'Sample-only packed reference codec; not a runnable transformed model. No model quality or acceleration claim.'});out('quant-result',last.data)});
$('optimize-run').onclick=()=>action(async()=>{const {v,meta}=await selectedSample(),start=performance.now(),result=ElliotExperiment.optimize(v,Number($('quant-threshold').value));last=await R.record('atomic-optimization',{meta,source_float32_sha256:await R.digest(new Float32Array(v).buffer),...result,elapsed_ms:performance.now()-start});out('optimize-result',last.data)});
$('layer-run').onclick=()=>action(async()=>{const {v,meta}=await selectedSample(),cols=Number($('layer-columns').value),raw=$('layer-activations').value.trim(),activations=raw?JSON.parse(raw):null;if(meta.shape&&(meta.shape.length!==2||meta.shape[1]!==cols||meta.offset%cols))throw Error('Choose a 2D tensor and a row-aligned sample matching its input columns');const n=Math.floor(v.length/cols)*cols,values=Float32Array.from(v).slice(0,n);const result=await ElliotResearchAgents.layer(values,cols,Number($('quant-threshold').value),activations);last=await R.record('layer-output',{meta,source_float32_sha256:await R.digest(values.buffer),activation_input_sha256:activations?await R.digest(new TextEncoder().encode(JSON.stringify(activations))):null,...result});out('layer-result',last.data)});
$('delegate-layer').onclick=()=>action(async()=>{
 if(!imported||!$('tensor-name').value)throw Error('Import and select a stored tensor first');
 const t=imported.tensors.find(x=>x.name===$('tensor-name').value),cols=Number($('layer-columns').value),start=Number($('tensor-offset').value||0),target=Number($('quant-threshold').value);
 if(t.shape.length!==2||t.shape[1]!==cols)throw Error('Choose a matrix tensor with matching columns');
 if($('layer-activations').value.trim())throw Error('Delegated mode uses frozen synthetic probes; direct study supports supplied activation vectors');
 const api=window.elliotBrowser,profiles=await api.request('/api/agents','GET'),grant={weight_id:imported.id,tensor:t.name,start,cols,target};
 const spec=ElliotJobs.validate([{agent_id:'auditor',objective:'Validate layer '+t.name+' from '+imported.name,kind:'layer_research',research_input:grant}],profiles);
 if(!confirm('Authorize local tensor sample research?\nFile: '+imported.name+'\nTensor: '+t.name+'\nStart: '+start+' · columns: '+cols+' · output error budget: '+target+'\nNo network or checkpoint changes.'))return;
 let thread=(await api.request('/api/threads','GET')).find(x=>x.id===threadId);
 if(!thread){thread=await api.request('/api/threads','POST',{title:'Atomic layer research',...window.ElliotWorkspace.context()});threadId=thread.id;await loadThreads()}
 void ElliotJobs.launch(spec,profiles,{thread_id:thread.id,room_id:thread.room_id||null},api.selected(),api).then(rows=>{$('research-status').textContent=rows[0].state==='completed'?'Research delivered to Subagents inbox.':'Research job '+rows[0].state}).catch(e=>{$('research-status').textContent=e.message});
 out('layer-result','Authorized research job. Check Subagents activity and deliveries.');
});
window.ElliotResearchView={open:r=>{last=r;out('layer-result',r.data);$('research-status').textContent='Opened research receipt '+r.id}};
$('benchmark-suite').onclick=()=>action(async()=>{const result=await ElliotResearchAgents.benchmark(window.elliotBrowser,status=>$('research-status').textContent=status);last=await R.record('frozen-benchmark',result);out('benchmark-suite-result',result)});
$('export-research').onclick=()=>{if(last)download('elliot-research-'+last.id+'.json',last);else out('research-status','Run a study first')};
$('benchmark-run').onclick=()=>action(async()=>{const prompt=$('benchmark-prompt').value.trim();if(!prompt)throw Error('Provide a benchmark prompt');const r=await window.elliotBrowser.benchmark(prompt);last=await R.record('generation',r);out('benchmark-result',r)});
$('research-agent').onclick=()=>action(async()=>{if(!last)throw Error('Run a quantization study or benchmark first');const r=await window.elliotBrowser.research(last);last=await R.record('research-agent',r);out('agent-research-result',r)});
$('import-doc').onclick=()=>action(async()=>{const file=$('doc-file').files[0];if(!file)throw Error('Select a plain text file');const d=await R.addDocument(file);out('doc-results','Saved '+d.name+' on device');await docList()});
async function docList(){const docs=await R.list('documents');$('doc-library').replaceChildren(new Option('Choose a document',''));for(const d of docs)$('doc-library').append(new Option(d.name,d.id))}
$('delete-doc').onclick=()=>action(async()=>{const id=$('doc-library').value;if(id){await R.remove('documents',id);await docList();out('doc-results','Deleted local document')}});
$('search-doc').onclick=()=>action(async()=>out('doc-results',await R.retrieve($('doc-query').value)));
$('research-history').onclick=()=>action(async()=>out('research-log',(await R.list('runs')).sort((a,b)=>b.created.localeCompare(a.created)).slice(0,12).map(r=>({id:r.id,type:r.type,created:r.created,data:r.data}))));
void weightList().catch(e=>out('research-status',e.message));void docList().catch(e=>out('research-status',e.message));
})();
