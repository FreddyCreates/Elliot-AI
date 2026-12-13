/* IndexedDB local documents, model files, and research receipts. */
globalThis.ElliotResearch=(()=>{
"use strict";
let opening;
function db(){if(!opening)opening=new Promise((resolve,reject)=>{const r=indexedDB.open('elliot.research.v1',1);r.onupgradeneeded=()=>{for(const name of ['documents','weights','runs'])r.result.createObjectStore(name,{keyPath:'id'})};r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)});return opening}
async function op(store,mode,fn){const d=await db();return new Promise((resolve,reject)=>{const t=d.transaction(store,mode),r=fn(t.objectStore(store));t.oncomplete=()=>resolve(r.result);t.onerror=()=>reject(t.error||r.error);t.onabort=()=>reject(t.error||Error('Storage aborted'))})}
const put=(s,v)=>op(s,'readwrite',o=>o.put(v)),get=(s,k)=>op(s,'readonly',o=>o.get(k)),list=s=>op(s,'readonly',o=>o.getAll()),keys=s=>op(s,'readonly',o=>o.getAllKeys()),remove=(s,k)=>op(s,'readwrite',o=>o.delete(k));
const id=()=>crypto.randomUUID(),now=()=>new Date().toISOString();
async function addDocument(file){if(file.size>1024*1024)throw Error('Document limit is 1 MB');const text=await file.text();const d={id:id(),name:file.name,text,created:now()};await put('documents',d);return d}
const tokens=s=>String(s).toLowerCase().match(/[\p{L}\p{N}]{2,}/gu)||[];
async function retrieve(query){const q=new Set(tokens(query));if(!q.size)return [];const out=[];for(const d of await list('documents')){for(let i=0;i<d.text.length;i+=1000){const text=d.text.slice(i,i+1200),words=tokens(text);const score=[...q].reduce((n,w)=>n+Number(words.includes(w)),0);if(score)out.push({name:d.name,offset:i,score,text})}}return out.sort((a,b)=>b.score-a.score).slice(0,4)}
async function importWeights(file){const tensors=await ElliotAtomic.header(file);const record={id:id(),name:file.name,bytes:file.size,file,tensors,created:now()};await put('weights',record);return {id:record.id,name:record.name,bytes:record.bytes,tensors:record.tensors}}
async function record(type,data){const r={id:id(),type,created:now(),data};await put('runs',r);return r}
async function digest(bytes){const hash=await crypto.subtle.digest('SHA-256',bytes);return Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,'0')).join('')}
return {put,get,list,keys,remove,addDocument,retrieve,importWeights,record,digest};
})();
