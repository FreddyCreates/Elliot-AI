/* Curated public ONNX weights; no arbitrary remote executable code. */
globalThis.ELLIOT_MODELS=Object.assign(Object.create(null),{
  "smol135":Object.freeze({label:"SmolLM2 135M",repo:"onnx-community/SmolLM2-135M-Instruct-ONNX-MHA",dtype:"q8",size:"~137 MB",tier:"Fast / light"}),
  "smol360":Object.freeze({label:"SmolLM2 360M",repo:"onnx-community/SmolLM2-360M-Instruct-ONNX",dtype:"q8",size:"~363 MB",tier:"Balanced"}),
  "qwen05":Object.freeze({label:"Qwen2.5 0.5B",repo:"onnx-community/Qwen2.5-0.5B-Instruct",dtype:"q8",size:"~512 MB",tier:"Recommended for quality"}),
  "qwenCoder":Object.freeze({label:"Qwen2.5 Coder 0.5B",repo:"onnx-community/Qwen2.5-Coder-0.5B-Instruct",dtype:"q8",size:"Check Hub",tier:"Coding candidate"}),
  "qwen3":Object.freeze({label:"Qwen3 0.6B",repo:"onnx-community/Qwen3-0.6B-ONNX",dtype:"q8",size:"~618 MB",tier:"Reasoning candidate · test on device"}),
  "coder15":Object.freeze({label:"Qwen2.5 Coder 1.5B",repo:"onnx-community/Qwen2.5-Coder-1.5B-Instruct",dtype:"q4",size:"~1.92 GB",tier:"Code · desktop / high RAM"}),
  "gemma270":Object.freeze({label:"Gemma 3 270M IT",repo:"onnx-community/gemma-3-270m-it-ONNX",dtype:"q8",size:"~545 MB weights",tier:"Instruct · external data · Gemma license"}),
  "smolClassic":Object.freeze({label:"SmolLM 135M Instruct · extra",repo:"onnx-community/SmolLM-135M-Instruct-ONNX",dtype:"q8",size:"~136 MB",tier:"Additional small chat · runtime candidate"}),
  "tinyllama":Object.freeze({label:"TinyLlama 1.1B Chat · extra",repo:"onnx-community/TinyLlama-1.1B-Chat-v1.0-ONNX",dtype:"q4",size:"~910 MB",tier:"Tablet/desktop · runtime candidate"}),
  "coder3b":Object.freeze({label:"Qwen2.5 Coder 3B · extra",repo:"onnx-community/Qwen2.5-Coder-3B-Instruct",dtype:"q4f16",size:"~2.4 GB",tier:"Large coding · high RAM / runtime candidate"}),
  "qwen15":Object.freeze({label:"Qwen2.5 1.5B",repo:"onnx-community/Qwen2.5-1.5B-Instruct",dtype:"q8",size:"~1.58 GB",tier:"Desktop / high memory"})
});

globalThis.ElliotModelRegistry=(()=>{
 const models=globalThis.ELLIOT_MODELS,base=new Set(Object.keys(models)),key='elliot.hub-models.v1';
 function validate(m){if(!m||typeof m.repo!=='string'||!/^[-a-zA-Z0-9_.]{1,96}\/[-a-zA-Z0-9_.]{1,96}$/.test(m.repo)||m.repo.split('/').some(x=>x==='.'||x==='..')||!['q8','q4','q4f16','fp16','fp32'].includes(m.dtype)||(m.revision!==undefined&&!/^[a-f0-9]{40}$/.test(m.revision)))throw Error('Invalid model descriptor');return Object.freeze({repo:m.repo,dtype:m.dtype,...(m.revision?{revision:m.revision}:{}),label:String(m.label||m.repo).slice(0,140),size:String(m.size||'Check Hub').slice(0,40),tier:'Hub candidate'})}
 function id(m){return 'hub:'+m.repo+':'+m.dtype+':'+m.revision}
 function persist(){if(typeof localStorage!=='undefined')localStorage.setItem(key,JSON.stringify(Object.entries(models).filter(([k])=>!base.has(k))))}
 function add(m){const v=validate(m);if(!v.revision)throw Error('Pin the Hub revision first');const k=id(v);if(!Object.hasOwn(models,k)&&Object.keys(models).length>=60)throw Error('Library full');models[k]=v;try{persist()}catch(e){delete models[k];throw e}return k}
 function remove(k){if(base.has(k))throw Error('Built-in models cannot be removed');const old=models[k];delete models[k];try{persist()}catch(e){models[k]=old;throw e}}
 if(typeof localStorage!=='undefined')try{for(const entry of JSON.parse(localStorage.getItem(key)||'[]').slice(0,50)){const v=validate(entry[1]);if(v.revision&&entry[0]===id(v))models[entry[0]]=v}}catch{}
 return {validate,add,remove,isBuiltIn:k=>base.has(k)};
})();
