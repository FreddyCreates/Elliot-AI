import './model-catalog.js';
import './model-cache.js';
import {pipeline,env} from 'https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2';
env.allowLocalModels=false;
// The explicit canonical cache owns model artifact writes; avoid duplicate library writes.
env.useBrowserCache=false;
env.useWasmCache=true;
if(env.backends?.onnx?.wasm)env.backends.onnx.wasm.numThreads=1;
let generator,active,busy=false,artifactCache;
self.onmessage=async e=>{
 const {id,messages,max,loadOnly,modelId,descriptor,offlineOnly=false}=e.data;
 if(busy){self.postMessage({id,error:'Worker already has an active inference'});return}
 busy=true;try{
  const model=Object.hasOwn(globalThis.ELLIOT_MODELS,modelId)?globalThis.ELLIOT_MODELS[modelId]:globalThis.ElliotModelRegistry.validate(descriptor);
  if(!Object.hasOwn(globalThis.ELLIOT_MODELS,modelId)&&!model.revision)throw Error('Hub model revision must be pinned');
  const start=performance.now();let loadMs=0,cacheReceipt=null;
  if(!generator||active!==modelId||artifactCache?.offline!==offlineOnly){
   if(generator)await generator.dispose();
   generator=null;active=null;
   // Resolve the exact same Hub URL on cold and warm starts. The fetch hook denies all cache misses in offline mode.
   env.allowLocalModels=false;
   env.allowRemoteModels=true;
   const cache=globalThis.ElliotModelCache.create({offline:offlineOnly,onStatus:progress=>self.postMessage({id,progress})});artifactCache={offline:offlineOnly,cache};env.fetch=cache.fetch;
   generator=await pipeline('text-generation',model.repo,{device:'wasm',dtype:model.dtype,local_files_only:false,...(model.revision?{revision:model.revision}:{}),progress_callback:p=>self.postMessage({id,progress:p.status==='progress'?'Downloading '+model.label+' · '+Math.round(p.progress||0)+'%':model.label+' · '+p.status})});
   active=modelId;cacheReceipt=await artifactCache.cache.flush();loadMs=performance.now()-start;
  }
  if(loadOnly){self.postMessage({id,text:'',model:model.label,metrics:{model_load_ms:loadMs,dtype:model.dtype,device:'wasm',artifact_cache:cacheReceipt}});return}
  self.postMessage({id,progress:model.label+' · generating reply…'});
  const genStart=performance.now();
  const output=await generator(messages,{max_new_tokens:max||180,do_sample:false,return_full_text:false});
  const value=output[0]?.generated_text;
  const text=typeof value==='string'?value:Array.isArray(value)?value.at(-1)?.content:'';
  if(typeof text!=='string'||!text.trim())throw Error('Model returned no text');
  const genMs=performance.now()-genStart;let tokens=null;try{tokens=generator.tokenizer.encode(text,{add_special_tokens:false}).length}catch{}self.postMessage({id,text:text.trim(),model:model.label,metrics:{model_load_ms:loadMs,generation_ms:genMs,output_retokenized_count:tokens,output_tokens_per_second_estimate:tokens===null?null:tokens/(genMs/1000),output_characters:text.length,device:'wasm',dtype:model.dtype,artifact_cache:cacheReceipt}});
 }catch(err){self.postMessage({id,error:String(err.message||err).slice(0,300)})}finally{busy=false}
};
