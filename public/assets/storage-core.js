/* Device-first encrypted backups, export and explicit user-selected model files. */
globalThis.ElliotStorage=(()=>{
"use strict";
const encoder=new TextEncoder(),decoder=new TextDecoder(),schema="elliot.vault.encrypted.v1";
const keys=["elliot.device.v1","elliot.forge.v1","elliot.model.v1","elliot.hub-models.v1"];
function b64(bytes){const parts=[];for(let i=0;i<bytes.length;i+=32768)parts.push(String.fromCharCode(...bytes.subarray(i,i+32768)));return btoa(parts.join(""))}
function un64(str){if(typeof str!=="string"||str.length>26000000)throw Error("Invalid encrypted data");return Uint8Array.from(atob(str),c=>c.charCodeAt(0))}
function validateBackup(value){if(!value||value.schema!=="elliot.vault.snapshot.v1"||typeof value.local!=="object"||!value.local||!Array.isArray(value.documents)||!Array.isArray(value.runs))throw Error("Unrecognized workspace snapshot");
 for(const [k,v] of Object.entries(value.local)){if(!keys.includes(k)||typeof v!=="string"||v.length>3500000)throw Error("Unsafe workspace key");if(k!=="elliot.model.v1")JSON.parse(v)}
 if(value.documents.length>300||value.runs.length>500)throw Error("Backup has too many records");
 for(const item of [...value.documents,...value.runs]){if(!item||typeof item!=="object"||typeof item.id!=="string"||item.id.length>100)throw Error("Invalid record")}
 const bytes=encoder.encode(JSON.stringify(value)).length;if(bytes>9500000)throw Error("Workspace exceeds 9.5 MB encrypted-backup limit");return value;
}
async function snapshot(){const local={};for(const key of keys){const v=localStorage.getItem(key);if(v!==null)local[key]=v}
 const documents=await ElliotResearch.list("documents"),runs=await ElliotResearch.list("runs");
 return validateBackup({schema:"elliot.vault.snapshot.v1",exported_at:new Date().toISOString(),local,documents,runs,excluded:["model browser cache","safetensors bytes","cloud credentials","live worker processes"]});
}
async function keyFor(pass,salt){if(typeof pass!=="string"||pass.length<12||pass.length>500)throw Error("Use a 12–500 character backup passphrase");
 const material=await crypto.subtle.importKey("raw",encoder.encode(pass),"PBKDF2",false,["deriveKey"]);
 return crypto.subtle.deriveKey({name:"PBKDF2",hash:"SHA-256",iterations:310000,salt},material,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
}
async function encrypt(pass,payload){validateBackup(payload);const salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12));
 const key=await keyFor(pass,salt);const bytes=encoder.encode(JSON.stringify(payload));const encrypted=await crypto.subtle.encrypt({name:"AES-GCM",iv},key,bytes);
 return {schema,salt:b64(salt),iv:b64(iv),iterations:310000,ciphertext:b64(new Uint8Array(encrypted)),created_at:new Date().toISOString()};
}
async function decrypt(pass,object){if(!object||object.schema!==schema||object.iterations!==310000)throw Error("Unsupported encrypted backup");
 const salt=un64(object.salt),iv=un64(object.iv),ciphertext=un64(object.ciphertext);
 if(salt.length!==16||iv.length!==12||ciphertext.length<16)throw Error("Invalid backup data");
 const key=await keyFor(pass,salt);let output;
 try{output=await crypto.subtle.decrypt({name:"AES-GCM",iv},key,ciphertext)}catch{throw Error("Incorrect passphrase or altered backup")}
 return validateBackup(JSON.parse(decoder.decode(output)));
}
async function archive(pass){return new Blob([JSON.stringify(await encrypt(pass,await snapshot()))],{type:"application/json"})}
async function restore(payload){validateBackup(payload);
 const old=await snapshot();let touched=false;
 async function apply(value){for(const k of keys){if(Object.hasOwn(value.local,k))localStorage.setItem(k,value.local[k]);else localStorage.removeItem(k)}
  for(const bucket of ["documents","runs"]){for(const record of await ElliotResearch.list(bucket))await ElliotResearch.remove(bucket,record.id);for(const record of value[bucket])await ElliotResearch.put(bucket,record)}
 }
 try{touched=true;await apply(payload)}catch(e){if(touched)try{await apply(old)}catch{}throw e}
 return {documents:payload.documents.length,runs:payload.runs.length,local_keys:Object.keys(payload.local).length,requires_reload:true};
}
function filename(){return "elliot-workspace-"+new Date().toISOString().replace(/[:.]/g,"-")+".encrypted.json"}
function download(blob,name){const u=URL.createObjectURL(blob),a=document.createElement("a");a.href=u;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),30000)}
const repoRx=/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/;
const safePath=p=>typeof p==="string"&&p.length<180&&p.split("/").every(s=>s&&![".",".."].includes(s)&&/^[A-Za-z0-9._-]+$/.test(s));
function link(repo,revision,file){if(!repoRx.test(repo)||!safePath(file)||!(revision==="main"||/^[0-9a-f]{40}$/.test(revision)))throw Error("Invalid model file path");return "https://huggingface.co/"+repo.split("/").map(encodeURIComponent).join("/")+"/resolve/"+revision+"/"+file.split("/").map(encodeURIComponent).join("/")+"?download=true"}
async function artifacts(model){if(!model||!repoRx.test(model.repo))throw Error("Select a model first");
 const r=await fetch("https://huggingface.co/api/models/"+model.repo+"?blobs=true",{cache:"no-store",signal:AbortSignal.timeout(30000)});
 if(!r.ok)throw Error("Hugging Face returned HTTP "+r.status);const meta=await r.json();
 if(meta.private||meta.gated)throw Error("This model needs separate access");
 const revision=model.revision||meta.sha;if(!/^[0-9a-f]{40}$/.test(revision))throw Error("Model revision unavailable");
 const names=new Map((Array.isArray(meta.siblings)?meta.siblings:[]).filter(x=>safePath(x.rfilename)).map(x=>[x.rfilename,x]));
 const suffix=({q8:"model_quantized",q4:"model_q4",q4f16:"model_q4f16",fp16:"model_fp16",fp32:"model"})[model.dtype];
 if(!suffix)throw Error("Unsupported precision");
 const base="onnx/"+suffix,weight=base+".onnx";if(!names.has(weight))throw Error("Selected ONNX format is missing from this revision");
 const list=["config.json","tokenizer.json","tokenizer_config.json","generation_config.json","special_tokens_map.json","vocab.json","merges.txt",weight,base+".onnx_data"].filter(x=>names.has(x));
 const result=list.map(path=>({path,bytes:names.get(path).size??null,url:link(model.repo,revision,path)}));
 return {repo:model.repo,revision,dtype:model.dtype,files:result,warning:"Weights are downloaded as separate native files. Loading a folder into Elliot is not yet supported; browser inference uses its own cache."};
}
async function writeFolder(bundle,progress){if(typeof window.showDirectoryPicker!=="function")throw Error("This browser does not support direct folder writing. Use native file links or Save to Files.");
 const dir=await window.showDirectoryPicker({mode:"readwrite"});let count=0;
 for(const file of bundle.files){let folder=dir;const segments=file.path.split("/");for(const part of segments.slice(0,-1))folder=await folder.getDirectoryHandle(part,{create:true});
  const handle=await folder.getFileHandle(segments.at(-1),{create:true});const writable=await handle.createWritable();
  try{const res=await fetch(file.url,{redirect:"follow"});if(!res.ok||!res.body)throw Error("Download failed: "+file.path+" HTTP "+res.status);await res.body.pipeTo(writable,{preventClose:false});count++;if(progress)progress(count,bundle.files.length)}catch(e){try{await writable.abort()}catch{}throw e}
 }
 return {files_written:count,directory:dir.name,model:bundle.repo,revision:bundle.revision};
}
async function capacity(){const estimate=await navigator.storage?.estimate?.();return {used_bytes:estimate?.usage??null,quota_bytes:estimate?.quota??null,persistent:await navigator.storage?.persisted?.()??null}}
return Object.freeze({snapshot,encrypt,decrypt,archive,restore,filename,download,artifacts,writeFolder,capacity,validateBackup,link});
})();