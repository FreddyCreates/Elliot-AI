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
$('quant-run').onclick=()=>action(async()=>{let v,meta;const offset=Number($('tensor-offset').value||0);if(imported&&$('tensor-name').value){const t=imported.tensors.find(t=>t.name===$('tensor-name').value);const s=await A.sample(imported.file,t,offset);v=s.values;meta={file:imported.name,tensor:t.name,shape:t.shape,source_dtype:s.sourceDtype,source_elements:s.sourceCount,offset:s.start,original_bit_ones:s.bitCounts}}else{v=JSON.parse($('sample-values').value);if(!Array.isArray(v)||v.some(x=>typeof x!=='number'))throw Error('Enter a JSON array of numbers');meta={source:'user-supplied numeric array'}}
 const start=performance.now(),distribution=A.distribution(v),sweep=A.sweep(v,Number($('quant-threshold').value)),elapsed=performance.now()-start;
 const sourceHash=await R.digest(new Float32Array(v).buffer);last=await R.record('quantization',{meta,source_float32_sha256:sourceHash,distribution,sweep,elapsed_ms:elapsed,scope:'Sample-only packed reference codec; not a runnable transformed model. No model quality or acceleration claim.'});out('quant-result',last.data)});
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
