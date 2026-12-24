/* Elliot Forge ChangeSet v1: bounded multi-file, staged and reversible. No external writes. */
globalThis.ElliotForgeChangeSet=(()=>{
"use strict";
const F=globalThis.ElliotForgeCore;
if(!F)throw Error("Forge core must load before changesets");
const clone=x=>JSON.parse(JSON.stringify(x));
const MAX_ACTIONS=6, MAX_PLAN_BYTES=26000, MAX_CONTENT=18000;
const bytes=x=>new TextEncoder().encode(JSON.stringify(x)).length;
function parse(text){
 if(typeof text!=="string"||text.length>MAX_PLAN_BYTES)throw Error("Agent response too large");
 const trimmed=text.trim().replace(/^\x60{3}(?:json)?\s*/i,"").replace(/\x60{3}$/,"").trim();
 const obj=JSON.parse(trimmed);
 if(!obj||!Array.isArray(obj.operations))throw Error("Expected JSON object with operations array");
 return obj;
}
function checkPlan(plan){
 if(!plan||!Array.isArray(plan.operations)||!plan.operations.length||plan.operations.length>MAX_ACTIONS||bytes(plan)>MAX_PLAN_BYTES)throw Error("Plan must contain 1-6 bounded file operations");
 const paths=new Set();
 for(const op of plan.operations){
  if(!op||!["create","replace_once","delete"].includes(op.op)||!F.validPath(op.path))throw Error("Invalid operation or file path");
  if(paths.has(op.path))throw Error("Each path may be changed only once per plan");
  paths.add(op.path);
  if(op.op==="create"&&(typeof op.content!=="string"||op.content.length>MAX_CONTENT))throw Error("Invalid new file");
  if(op.op==="replace_once"&&(typeof op.find!=="string"||!op.find||op.find.length>3500||typeof op.replace!=="string"||op.replace.length>MAX_CONTENT))throw Error("Invalid exact replacement");
  if(Object.keys(op).some(k=>!["op","path","content","find","replace","reason"].includes(k)))throw Error("Unknown operation property");
 }
 return plan.operations;
}
async function stage(project,plan){
 const valid=F.check(project);if(!valid.valid)throw Error("Original project invalid: "+valid.errors.join("; "));
 const operations=checkPlan(plan),next=clone(project),manifest=[];
 for(const op of operations){
  const before=Object.hasOwn(next.files,op.path)?next.files[op.path]:null;
  let after=null;
  if(op.op==="create"){
   if(before!==null)throw Error("File already exists: "+op.path);
   after=op.content;
  }else if(op.op==="replace_once"){
   if(before===null)throw Error("Cannot edit missing file: "+op.path);
   const i=before.indexOf(op.find);
   if(i===-1||i!==before.lastIndexOf(op.find))throw Error("Exact find string must occur once in "+op.path);
   after=before.replace(op.find,op.replace);
   if(after===before)throw Error("No source change in "+op.path);
  }else{
   if(before===null)throw Error("Cannot delete missing file: "+op.path);
  }
  if(after===null)delete next.files[op.path];else next.files[op.path]=after;
  manifest.push({op:op.op,path:op.path,before_bytes:before===null?0:new TextEncoder().encode(before).length,after_bytes:after===null?0:new TextEncoder().encode(after).length,reason:String(op.reason||"").slice(0,160)});
 }
 const tested=F.check(next);
 if(!tested.valid)throw Error("Candidate rejected: "+tested.errors.join("; "));
 const base=await F.fingerprint(project),target=await F.fingerprint(next);
 if(base===target)throw Error("No effective changes");
 return Object.freeze({schema:"elliot.forge.changeset.v1",project_id:project.id,base_revision:project.revision,base_sha256:base,candidate_sha256:target,manifest,operations:clone(operations),candidate:next,baseline:clone(project),validation:tested});
}
async function commit(project,staged){
 if(!staged||staged.schema!=="elliot.forge.changeset.v1"||project.id!==staged.project_id||project.revision!==staged.base_revision)throw Error("Stale changeset or different project");
 if(await F.fingerprint(project)!==staged.base_sha256)throw Error("Project changed after staging. Re-stage before applying.");
 if(await F.fingerprint(staged.candidate)!==staged.candidate_sha256)throw Error("Staged files were modified; request a fresh review");
 const changed=clone(staged.candidate);
 changed.revision=(Number(project.revision)||0)+1;
 const record={type:"agent.changeset.applied",at:new Date().toISOString(),data:{base_sha256:staged.base_sha256,candidate_sha256:staged.candidate_sha256,manifest:staged.manifest}};
 changed.events=[...(project.events||[]).slice(-39),record];
 const checked=F.check(changed);
 if(!checked.valid)throw Error("Final validation failed");
 return changed;
}
async function rollback(project,undo){
 if(!undo||undo.schema!=="elliot.forge.rollback.v1"||project.id!==undo.project_id||project.revision!==undo.applied_revision)throw Error("Rollback is stale or belongs to another project");
 if(await F.fingerprint(project)!==undo.applied_sha256)throw Error("Project changed since apply. Refusing destructive rollback.");
 const restored=clone(undo.before);
 restored.revision=project.revision+1;
 restored.events=[...(project.events||[]).slice(-39),{type:"agent.changeset.rolled_back",at:new Date().toISOString(),data:{restored_sha256:undo.base_sha256}}];
 const test=F.check(restored);
 if(!test.valid||await F.fingerprint(restored)!==undo.base_sha256)throw Error("Restored source mismatch");
 return restored;
}
async function receipt(before,after){
 return {schema:"elliot.forge.rollback.v1",project_id:before.id,applied_revision:after.revision,applied_sha256:await F.fingerprint(after),base_sha256:await F.fingerprint(before),before:clone(before),created_at:new Date().toISOString()};
}
function prompt(project,goal){
 if(typeof goal!=="string"||goal.trim().length<10||goal.length>1000)throw Error("Describe a concrete project goal (10-1000 chars)");
 const files=Object.entries(project.files).map(([path,text])=>({path,bytes:text.length,source:text.slice(0,2600)}));
 return "You are Elliot's project coding agent. Return ONLY strict JSON with operations array, 1 to 6 items. Operations: {op:'replace_once',path,find,replace,reason}, {op:'create',path,content,reason}, {op:'delete',path,reason}. Use JSON double quotes. Edit only what is necessary; the find text MUST occur exactly once. Preserve working behavior. You may edit multiple source files. No markdown. No unreviewed publishing, dependencies, secrets or remote API assumptions. Project: "+project.type+" "+project.name+". Goal: "+goal+". Project files: "+JSON.stringify(files).slice(0,11000);
}
return Object.freeze({parse,checkPlan,stage,commit,rollback,receipt,prompt});
})();