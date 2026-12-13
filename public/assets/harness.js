/* Model-independent control plane. No tool execution without review. */
globalThis.ElliotHarness=(()=>{
"use strict";
function validate(value,catalog){
 if(!value||!Array.isArray(value.steps)||value.steps.length<1||value.steps.length>6)throw Error('Expected 1–6 proposed steps');
 return value.steps.map(s=>{
  if(!s||typeof s.tool!=='string'||!s.args||typeof s.args!=='object'||Array.isArray(s.args))throw Error('Invalid proposed step');
  const name=s.tool.replace(/^elliot_/,'');
  const tool=catalog.find(t=>t.name==='elliot_'+name);
  if(!tool)throw Error('Tool is not available: '+name);
  const required=tool.inputSchema.required||[],keys=Object.keys(s.args);
  if(keys.length!==required.length||required.some(k=>typeof s.args[k]!=='string')||keys.some(k=>!required.includes(k)))throw Error('Invalid arguments for '+name);
  if(JSON.stringify(s.args).length>5000)throw Error('Tool input too large');
  return {tool:name,args:s.args,reason:typeof s.reason==='string'?s.reason.slice(0,300):'Model proposed tool'};
 });
}
function parse(text,catalog){
 const clean=text.trim().replace(/^\x60\x60\x60(?:json)?\s*/i,'').replace(/\x60\x60\x60$/,'').trim();
 return validate(JSON.parse(clean),catalog);
}
function explicit(text){
 const input=text.trim();
 const matrix=input.match(/^(matrix_multiply|attention_block|vector_rank)\s+([\s\S]+)$/i);
 if(matrix&&matrix[2].length<=4500){try{const data=JSON.parse(matrix[2]);if(data&&typeof data==='object'&&!Array.isArray(data))return [{tool:matrix[1].toLowerCase(),args:{matrix_json:JSON.stringify(data)},reason:'Explicit MatDaemon computation request'}]}catch{}}
 const math=input.match(/^(?:please\s+)?(?:calculate|compute|evaluate|what is)\s+([0-9().+*/%\s-]+)\??$/i);
 if(math&&math[1].trim().length<=180&&/[+*/%\-]/.test(math[1]))return [{tool:'calculate',args:{expression:math[1].trim()},reason:'Explicit arithmetic request'}];
 const stats=input.match(/^(?:please\s+)?(?:summarize|analyze|average|mean of|calculate the mean of)\s+(?:these numbers[: ]+)?(\[[-+0-9.,\s]+\]|[-+0-9.]+(?:\s*,\s*[-+0-9.]+)+)\s*\??$/i);
 if(stats){try{const raw=stats[1].trim();const values=JSON.parse(raw.startsWith('[')?raw:'['+raw+']');if(Array.isArray(values)&&values.length<=256&&values.length&&values.every(Number.isFinite))return [{tool:'summarize_numbers',args:{values_json:JSON.stringify(values)},reason:'Explicit numeric analysis request'}]}catch{}}
 const hash=input.match(/^(?:please\s+)?(?:sha-?256|hash)\s+(?:of\s+)?(?:text\s+)?["'](.{1,3000})["']$/i);
 if(hash)return [{tool:'sha256_text',args:{text:hash[1]},reason:'Explicit SHA-256 request'}];
 return null;
}
function capabilityQuestion(text){return /^(?:hi|hello|hey)(?:\s+elliot)?[!.?\s]*$/i.test(text.trim())||/^(?:what can (?:we|you) do|who are you|what is elliot|what can you help (?:me )?with)[?.!\s]*$/i.test(text.trim())}
function capabilityAnswer(manifest){return "I'm Elliot, your AI workspace. We can chat, write and plan, or use real Python tools for arithmetic, statistics, numeric work graphs and SHA-256. When listed in the live catalog, MatDaemon adds matrix multiplication, attention and vector ranking. In Work, I prepare exact tool calls for your approval; results and evidence are recorded in this device workspace. Vault stores your notes, and Connections offers model and agent discovery. Choose a local model below. Try “calculate 18*7+4” or “summarize 12, 8, 24, 16”. No external account access or remote workers are enabled here. Available tools: "+manifest.tools.map(t=>t.name).join(', ')+'.'}
function plannerPrompt(catalog){return 'You are Elliot AI Work planner. Return ONLY valid JSON {"steps":[{"tool":"calculate","args":{"expression":"18*7+4"},"reason":"Compute result"}]}. Use only the following real tools and required string arguments. Never claim execution. '+JSON.stringify(catalog.map(t=>({tool:t.name.replace(/^elliot_/,''),required:t.inputSchema.required,description:t.description,properties:t.inputSchema.properties})))}
return {validate,parse,explicit,capabilityQuestion,capabilityAnswer,plannerPrompt};
})();
