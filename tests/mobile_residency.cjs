const assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const source=fs.readFileSync('public/assets/mobile-runtime.js','utf8');
const tick=()=>new Promise(setImmediate),deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}};
function fixture({withLocks=true,marker=null,safe=false,mobile=true}={}){
 const state=new Map([['elliot.model.v1','qwen05']]);if(marker)state.set('elliot.inference.active.v1',marker);let locked=false;
 const locks={request:async(name,opts,fn)=>{if(locked)return fn(null);locked=true;try{return await fn({name})}finally{locked=false}}};
 const storage={getItem:k=>state.get(k)||null,setItem:(k,v)=>state.set(k,v),removeItem:k=>state.delete(k)};
 const ctx={navigator:{userAgent:mobile?'iPhone':'Desktop',...(withLocks?{locks}:{})},document:{hidden:false},sessionStorage:storage,localStorage:storage,location:{search:safe?'?safe=1':''},URLSearchParams,confirm:()=>true};
 vm.createContext(ctx);vm.runInContext(source,ctx);return {r:ctx.ElliotMobileRuntime,state,ctx,locks,locked:()=>locked};
}
(async()=>{
 const f=fixture(),r=f.r;assert(r.canKeep('smol135'));assert(!r.canKeep('qwen15'));
 const first=deferred(),starting=r.guard(()=>first.promise,()=>true);await tick();assert(f.locked());await assert.rejects(r.guard(async()=>2),/Another local inference/);first.resolve(1);assert.equal(await starting,1);assert(f.locked());
 const work=deferred(),next=r.guard(()=>work.promise,()=>true);await assert.rejects(r.guard(async()=>99),/Another local inference/);r.release();assert(f.locked(),'release cannot unlock active generation');work.resolve(2);assert.equal(await next,2);await tick();assert(!f.locked());
 assert.equal(await r.guard(async()=>3,()=>true),3);assert(f.locked());assert.equal(await r.guard(async()=>4,()=>false),4);await tick();assert(!f.locked(),'warm reuse must honor keep=false');
 await r.guard(async()=>1,()=>true);await assert.rejects(r.guard(async()=>{throw Error('test')},()=>true),/test/);await tick();assert(!f.locked(),'warm reuse failure releases lease');
 const external=deferred(),held=f.locks.request('elliot.local.subagent.v1',{ifAvailable:true},()=>external.promise);await assert.rejects(r.guard(async()=>3),/Another local agent/);external.resolve();await held;
 r.begin('smol135','job');r.end('chat');assert.equal(f.state.get('elliot.inference.active.v1'),'smol135');assert.throws(()=>r.begin('smol135','chat'),/owns/);r.end('job');assert(!f.state.has('elliot.inference.active.v1'));
 const recovery=fixture({marker:'qwen15'});assert(recovery.r.recovered);assert.equal(recovery.r.interruptedModel,'qwen15');assert.equal(recovery.state.get('elliot.model.v1'),'qwen05');assert(!recovery.state.has('elliot.inference.active.v1'));assert(fixture({safe:true}).r.recovered);assert(!fixture().r.recovered);
 f.ctx.document.hidden=true;assert(!r.canKeep('smol135'));const rows=[{role:'system',content:'identity'},...Array.from({length:12},()=>({role:'user',content:'history'}))];assert.equal(r.messages(rows).length,7);assert.equal(r.messages(rows)[0].content,'identity');
 for(const config of [{withLocks:false},{mobile:false}]){const g=fixture(config),d=deferred(),p=g.r.guard(()=>d.promise);await assert.rejects(g.r.guard(async()=>0),/Another local inference/);d.resolve(5);assert.equal(await p,5);assert.equal(await g.r.guard(async()=>6),6)}
 console.log('12+ mobile residency, cross-tab exclusion, overlap, marker ownership, recovery and fallback assertions passed (fixture locks; not physical device)');
})().catch(e=>{console.error(e);process.exitCode=1});
