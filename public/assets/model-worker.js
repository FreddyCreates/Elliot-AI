import './model-catalog.js';
import {pipeline,env} from 'https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2';
env.allowLocalModels=false;
env.useBrowserCache=true;
env.useWasmCache=true;
if(env.backends?.onnx?.wasm)env.backends.onnx.wasm.numThreads=1;
let generator,active;
self.onmessage=async e=>{
 const {id,messages,max,loadOnly,modelId}=e.data;
 try{
  const model=globalThis.ELLIOT_MODELS[modelId];
  if(!Object.hasOwn(globalThis.ELLIOT_MODELS,modelId))throw Error('Unknown local model');
  const start=performance.now();let loadMs=0;
  if(!generator||active!==modelId){
   if(generator)await generator.dispose();
   generator=null;active=null;
   generator=await pipeline('text-generation',model.repo,{device:'wasm',dtype:model.dtype,local_files_only:!navigator.onLine,progress_callback:p=>self.postMessage({id,progress:p.status==='progress'?'Downloading '+model.label+' · '+Math.round(p.progress||0)+'%':model.label+' · '+p.status})});
   active=modelId;loadMs=performance.now()-start;
  }
  if(loadOnly){self.postMessage({id,text:'',model:model.label});return}
  self.postMessage({id,progress:model.label+' · generating reply…'});
  const genStart=performance.now();
  const output=await generator(messages,{max_new_tokens:max||180,do_sample:false,return_full_text:false});
  const value=output[0]?.generated_text;
  const text=typeof value==='string'?value:Array.isArray(value)?value.at(-1)?.content:'';
  if(typeof text!=='string'||!text.trim())throw Error('Model returned no text');
  const genMs=performance.now()-genStart;let tokens=null;try{tokens=generator.tokenizer.encode(text,{add_special_tokens:false}).length}catch{}self.postMessage({id,text:text.trim(),model:model.label,metrics:{model_load_ms:loadMs,generation_ms:genMs,output_retokenized_count:tokens,output_tokens_per_second_estimate:tokens===null?null:tokens/(genMs/1000),output_characters:text.length,device:'wasm',dtype:model.dtype}});
 }catch(err){self.postMessage({id,error:String(err.message||err).slice(0,300)})}
};
