import {pipeline,env} from 'https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2';
env.allowLocalModels=false;
env.useBrowserCache=true;
if(env.backends?.onnx?.wasm)env.backends.onnx.wasm.numThreads=1;
let generator;
const model='onnx-community/SmolLM2-135M-Instruct-ONNX-MHA';
self.onmessage=async e=>{
 const {id,messages,max,loadOnly}=e.data;
 try{
  if(!generator)generator=await pipeline('text-generation',model,{device:'wasm',dtype:'q8',progress_callback:p=>self.postMessage({id,progress:p.status==='progress'?'Downloading model '+Math.round(p.progress||0)+'%':p.status})});
  if(loadOnly){self.postMessage({id,text:'',model});return}
  self.postMessage({id,progress:'Elliot is generating a reply…'});
  const output=await generator(messages,{max_new_tokens:max||180,do_sample:false,return_full_text:false});
  const value=output[0]?.generated_text;
  const text=typeof value==='string'?value:Array.isArray(value)?value.at(-1)?.content:'';
  if(typeof text!=='string'||!text.trim())throw Error('Model returned no text');
  self.postMessage({id,text:text.trim(),model});
 }catch(err){self.postMessage({id,error:String(err.message||err).slice(0,300)})}
};
