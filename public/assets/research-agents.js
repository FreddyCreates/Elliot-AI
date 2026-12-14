/* Local research tool agents: bounded worker + frozen generation checks. */
globalThis.ElliotResearchAgents=(()=>{
"use strict";
const suite=Object.freeze([
 Object.freeze({id:'arithmetic',prompt:'What is 17 plus 26? Reply with just the number.',expected:'43'}),
 Object.freeze({id:'retrieval',prompt:'Read this record: item A is amber, item B is cobalt, item C is jade. What color is item B? Reply with one word.',expected:'cobalt'}),
 Object.freeze({id:'instruction',prompt:'Return only the word orbit, lowercase, without punctuation.',expected:'orbit'}),
 Object.freeze({id:'logic',prompt:'All tulips are plants. No plants are machines. Can a tulip be a machine? Answer yes or no only.',expected:'no'}),
 Object.freeze({id:'coding',prompt:'In Python, what is len([4, 8, 12])? Reply with just the number.',expected:'3'})
]);
let active=false;
const norm=s=>String(s).trim().toLowerCase().replace(/[.!?]$/,'').trim();
function score(text,expected){return norm(text)===norm(expected)}
function layer(values,cols,target,activations=null,signal=null){return new Promise((resolve,reject)=>{
 if(signal?.aborted){reject(Error('Cancelled by user'));return}
 const worker=new Worker('/assets/research-worker.js');let done=false;
 const finish=(err,value)=>{if(done)return;done=true;clearTimeout(timer);signal?.removeEventListener('abort',cancel);worker.terminate();err?reject(err):resolve(value)};
 const cancel=()=>finish(Error('Cancelled by user'));const timer=setTimeout(()=>finish(Error('Numerical research deadline exceeded')),30000);signal?.addEventListener('abort',cancel,{once:true});
 worker.onmessage=e=>e.data.error?finish(Error(e.data.error)):finish(null,e.data);
 worker.onerror=()=>finish(Error('Local numerical worker failed'));worker.postMessage({values,cols,target,activations});
})}
async function benchmark(api,progress=()=>{}){
 if(active)throw Error('A benchmark suite is already running');active=true;
 const selected=api.selected(),model=globalThis.ELLIOT_MODELS[selected],cases=[],start=performance.now();
 try{
 for(const test of suite){
  if(api.selected()!==selected)throw Error('Model selection changed; benchmark aborted');
  progress('Evaluating '+test.id+' ('+(cases.length+1)+'/'+suite.length+')');
  try{const r=await api.benchmark(test.prompt);if(api.selected()!==selected)throw Error('Model changed');cases.push({id:test.id,prompt:test.prompt,expected:test.expected,actual:r.text,passed:score(r.text,test.expected),wall_ms:r.wall_ms,model_load_ms:r.model_load_ms??null,generation_ms:r.generation_ms??null,output_tokens_per_second_estimate:r.output_tokens_per_second_estimate??null,storage_origin_estimate:r.storage_origin_estimate??null})}
  catch(e){cases.push({id:test.id,prompt:test.prompt,expected:test.expected,passed:false,error:String(e.message||e).slice(0,300)});break}
 }
 const measured=cases.filter(x=>!x.error);return {schema:'elliot.frozen-probe.v1',model:{id:selected,repo:model.repo,revision:model.revision||null,dtype:model.dtype},suite_id:'elliot-smoke-5-v1',cases,completed:measured.length,total:suite.length,passed:cases.filter(x=>x.passed).length,elapsed_ms:performance.now()-start,scope:'Five public exact-match smoke probes, not a general quality benchmark. Output token count is re-tokenized estimate; origin storage is not RAM. Unpinned model revisions may change.'}
 }finally{active=false}
}
return Object.freeze({layer,benchmark,score,suite});
})();
