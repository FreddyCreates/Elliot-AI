/* Frozen block holdout experiment, independent decoder replay, no model quality claim. */
globalThis.ElliotExperiment=(()=>{
"use strict";
const A=globalThis.ElliotAtomic, thresholds=Object.freeze([0,.005,.01,.02,.03,.05,.08,.12,.2]);
function measure(v,mode,threshold){
 const p=A.pack(v,mode,threshold),out=A.unpack(p,v.length);let err=0,energy=0;
 for(let i=0;i<v.length;i++){err+=(v[i]-out[i])**2;energy+=v[i]**2}
 const relative=energy?Math.sqrt(err/energy):0;
 return {...p.metrics,replayed_relative_l2:relative,decode_verified:Math.abs(relative-p.metrics.relative_l2)<=1e-12*Math.max(1,relative)};
}
function optimize(input,target=.025){
 const v=Float32Array.from(input);
 if(v.length<320||v.length>65536||v.some(x=>!Number.isFinite(x))||!Number.isFinite(target)||target<0||target>1)throw Error('Use 320–65536 finite values and error budget 0–1');
 const train=[],holdout=[];
 for(let i=0,b=0;i<v.length;i+=64,b++)for(const x of v.subarray(i,i+64))(b%5===4?holdout:train).push(x);
 const baseline=measure(train,'int8',0),trials=thresholds.map(threshold=>({threshold,...measure(train,'mixed',threshold)}));
 const chosen=trials.filter(x=>x.decode_verified&&x.replayed_relative_l2<=target).sort((a,b)=>a.packed_bytes-b.packed_bytes||a.replayed_relative_l2-b.replayed_relative_l2)[0];
 const reference=measure(holdout,'int8',0),candidate=chosen?measure(holdout,'mixed',chosen.threshold):null;
 const passed=!!candidate&&candidate.decode_verified&&candidate.replayed_relative_l2<=target&&candidate.packed_bytes<reference.packed_bytes;
 return {schema:'elliot.atomic-holdout.v1',target,train_count:train.length,holdout_count:holdout.length,split:'Every fifth contiguous 64-element block held out',baseline_train:baseline,trials,selected_threshold:chosen?.threshold??null,baseline_holdout:reference,candidate_holdout:candidate,passed,decision:passed?'Candidate meets sample byte and error gates':'Retain INT8 baseline; sample gate not met',scope:'Packed tensor sample reconstruction only; not a converted checkpoint or model quality benchmark'};
}
return {optimize};
})();
