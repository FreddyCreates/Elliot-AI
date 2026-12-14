/* Actual user-approved Vercel preview deployment for validated Elliot Forge sources. */
(()=>{'use strict';
const $=id=>document.getElementById(id),button=$('forge-vercel-deploy'),target=$('forge-vercel-result');
const say=s=>{target.textContent=String(s)};
async function call(path,payload){
 const res=await fetch('/api/public/forge/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),cache:'no-store',credentials:'omit'});
 const data=await res.json().catch(()=>({}));
 if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'Deployment API HTTP '+res.status);
 return data;
}
async function digest(files){
 const ordered=Object.entries(files).sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0);
 const bytes=new TextEncoder().encode(JSON.stringify(ordered));
 const result=await crypto.subtle.digest('SHA-256',bytes);
 return [...new Uint8Array(result)].map(b=>b.toString(16).padStart(2,'0')).join('');
}
button.onclick=async()=>{
 button.disabled=true;target.replaceChildren();
 const token=$('forge-vercel-token').value.trim();
 try{
  if(!$('forge-vercel-approve').checked)throw Error('Approve the PREVIEW deployment explicitly. Vercel may charge your account.');
  if(token.length<12)throw Error('Enter a temporary Vercel API token');
  const project=$('forge-vercel-name').value.trim();
  if(!/^[A-Za-z][A-Za-z0-9-]{1,89}$/.test(project))throw Error('Specify an existing Vercel project');
  const workspace=globalThis.ElliotForgeStudio?.snapshot();
  if(!workspace)throw Error('Select a saved project in Project Forge');
  const validation=ElliotForgeCore.check(workspace);
  if(!validation.valid)throw Error('Source validation failed: '+validation.errors.join('; '));
  const approved_digest=await digest(workspace.files);
  say('Submitting approved source as a Vercel preview…');
  const created=await call('preview',{token,project,files:workspace.files,approved_digest,approved:true});
  if(!created.id)throw Error('No deployment ID returned by Vercel');
  say('Vercel accepted '+created.id+'. State: '+created.readyState);
  let result=created;
  for(let count=0;count<10;count++){
   if(result.ready===true||result.readyState==='READY'||result.state==='READY')break;
   if(['ERROR','CANCELED','CANCELLED'].includes(result.state||result.readyState))break;
   await new Promise(resolve=>setTimeout(resolve,3000));
   result=await call('preview/status',{token,deployment_id:created.id});
   say('Checking preview '+created.id+': '+(result.state||result.readyState));
  }
  const ready=result.ready===true||result.state==='READY'||result.readyState==='READY';
  await ElliotResearch.record('forge.preview.deployment',{schema:'elliot.forge.preview.v1',at:new Date().toISOString(),project:workspace.name,source_sha256:approved_digest,deployment_id:created.id,ready,preview_url:ready?(result.url||created.url||null):null});
  if(ready){
   const url=result.url||created.url;
   if(!/^https:\/\/[A-Za-z0-9.-]+\.vercel\.app\/?$/.test(url||''))throw Error('Deployment READY but returned no trusted preview URL');
   const anchor=document.createElement('a');anchor.href=url;anchor.target='_blank';anchor.rel='noopener noreferrer';anchor.textContent='Open actual Vercel preview: '+url;
   target.replaceChildren(anchor);
  }else say('Preview submitted, not ready: '+(result.state||result.readyState)+'. Check Vercel for build results.');
 }catch(err){say('Preview not confirmed: '+(err?.message||err))}
 finally{$('forge-vercel-token').value='';$('forge-vercel-approve').checked=false;button.disabled=false}
};
})();
