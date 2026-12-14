/* Bounded activation-output research. Does not change the inference checkpoint. */
globalThis.ElliotLayerResearch=(()=>{
"use strict";
const A=globalThis.ElliotAtomic, thresholds=Object.freeze([0,.005,.01,.02,.03,.05,.08,.12,.2]);
function probes(cols,seed,count){
 let state=seed>>>0;const rand=()=>{state^=state<<13;state^=state>>>17;state^=state<<5;return (state>>>0)/4294967296};
 return Array.from({length:count},(_,i)=>Float32Array.from({length:cols},(_,j)=>{const x=rand()*2-1;return i%3===0?x:i%3===1?(j%7===0?x*4:x*.25):x*(1+(j%5))}));
}
function matvec(weights,x,cols){const y=new Float64Array(weights.length/cols);for(let r=0;r<y.length;r++){let v=0;for(let c=0;c<cols;c++)v+=weights[r*cols+c]*x[c];y[r]=v}return y}
function measure(weights,restored,inputs,cols){let energy=0,err=0,worst=0,maxAbsolute=0;for(const x of inputs){const a=matvec(weights,x,cols),b=matvec(restored,x,cols);let e=0,n=0;for(let i=0;i<a.length;i++){const d=a[i]-b[i];e+=d*d;n+=a[i]*a[i];maxAbsolute=Math.max(maxAbsolute,Math.abs(d))}err+=e;energy+=n;worst=Math.max(worst,Math.sqrt(e/Math.max(n,1e-30)))}return {relative_output_l2:Math.sqrt(err/Math.max(energy,1e-30)),worst_probe_relative_l2:worst,max_absolute_output_error:maxAbsolute,probe_count:inputs.length}}
function run(input,cols,target=.025,activations=null){
 if(!Number.isInteger(cols)||cols<2||cols>1024||!Number.isFinite(target)||target<0||target>1)throw Error('Invalid column count or output error budget');
 const w=Float32Array.from(input);if(w.length<cols*2||w.length>65536||w.length%cols||w.some(x=>!Number.isFinite(x)))throw Error('Use 2+ complete finite matrix rows, at most 65,536 values');
 let train,holdout,source;
 if(activations!==null){if(!Array.isArray(activations)||activations.length<10||activations.length>32||activations.some(v=>!Array.isArray(v)||v.length!==cols||v.some(x=>typeof x!=='number'||!Number.isFinite(x)||Math.abs(x)>1e6)))throw Error('Supply 10–32 finite activation rows matching the column count');train=activations.filter((_,i)=>i%5!==4).map(v=>Float32Array.from(v));holdout=activations.filter((_,i)=>i%5===4).map(v=>Float32Array.from(v));source='User-supplied activation vectors; every fifth vector held out'}
 else{train=probes(cols,0x4ae72819,12);holdout=probes(cols,0xb9175e21,8);source='Synthetic deterministic probes; fixed distinct training and holdout seeds'}
 const base=A.pack(w,'int8'),baseDecoded=A.unpack(base,w.length);
 const trials=thresholds.map(threshold=>{const p=A.pack(w,'mixed',threshold),d=A.unpack(p,w.length);return {threshold,...p.metrics,...measure(w,d,train,cols)}});
 const chosen=trials.filter(t=>t.worst_probe_relative_l2<=target).sort((a,b)=>a.packed_bytes-b.packed_bytes||a.relative_output_l2-b.relative_output_l2||a.threshold-b.threshold)[0]||null;
 const baseline_holdout={...base.metrics,...measure(w,baseDecoded,holdout,cols)};
 let candidate_holdout=null;
 if(chosen){const p=A.pack(w,'mixed',chosen.threshold),d=A.unpack(p,w.length);candidate_holdout={...p.metrics,...measure(w,d,holdout,cols)}}
 const passed=!!candidate_holdout&&candidate_holdout.worst_probe_relative_l2<=target&&candidate_holdout.packed_bytes<baseline_holdout.packed_bytes;
 return {schema:'elliot.layer-output.v1',rows:w.length/cols,columns:cols,source,train_count:train.length,holdout_count:holdout.length,target,baseline_train:{...base.metrics,...measure(w,baseDecoded,train,cols)},trials,selected_threshold:chosen?.threshold??null,baseline_holdout,candidate_holdout,passed,decision:passed?'Sample candidate meets held-out output error and byte gates':'Retain INT8; no promoted sample candidate',scope:'Reference CPU matrix-vector outputs on sampled weights; no executable model conversion, inference acceleration or end-to-end quality claim'};
}
return Object.freeze({run,matvec});
})();
