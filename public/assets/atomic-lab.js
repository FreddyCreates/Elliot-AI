/* Local, bounded tensor research; no imported executable code. */
globalThis.ElliotAtomic=(()=>{
"use strict";
const MAX=65536, WIDTH={F32:4,F16:2,BF16:2};
function half(x){const sign=(x&32768)?-1:1,e=(x>>>10)&31,m=x&1023;return e===0?sign*m*2**-24:e===31?(m?NaN:sign*Infinity):sign*(1+m/1024)*2**(e-15)}
const scratch=new DataView(new ArrayBuffer(4));
function f32bits(x){scratch.setFloat32(0,x,true);return scratch.getUint32(0,true)}
function bf16(x){scratch.setUint32(0,x<<16,true);return scratch.getFloat32(0,true)}
async function header(file){
 if(!(file instanceof Blob)||file.size<10)throw Error('Select a valid safetensors file');
 const n=Number(new DataView(await file.slice(0,8).arrayBuffer()).getBigUint64(0,true));
 if(!Number.isSafeInteger(n)||n<2||n>4*1024*1024||8+n>file.size)throw Error('Invalid or oversized safetensors header');
 const obj=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(await file.slice(8,8+n).arrayBuffer()));
 if(!obj||Array.isArray(obj)||typeof obj!=='object')throw Error('Invalid tensor header');
 const rows=[];let count=0;
 for(const [name,t] of Object.entries(obj)){
  if(name==='__metadata__')continue;
  if(++count>20000)throw Error('Tensor count exceeds inspection limit');
  if(!t||!Array.isArray(t.shape)||!Array.isArray(t.data_offsets)||t.data_offsets.length!==2||t.shape.length>16||t.shape.some(v=>!Number.isSafeInteger(v)||v<0))throw Error('Invalid tensor metadata');
  const [a,b]=t.data_offsets,total=t.shape.reduce((v,d)=>v*d,1);
  if(!Number.isSafeInteger(total)||!Number.isSafeInteger(a)||!Number.isSafeInteger(b)||a<0||b<a||8+n+b>file.size)throw Error('Invalid tensor bounds');
  if(WIDTH[t.dtype]&&total*WIDTH[t.dtype]!==b-a)throw Error('Tensor byte length does not match shape');
  rows.push({name,dtype:t.dtype,shape:t.shape,count:total,offset:8+n+a,bytes:b-a,supported:Object.hasOwn(WIDTH,t.dtype)});
 }
 return rows;
}
async function sample(file,t,start=0,limit=MAX){
 if(!t.supported||!Number.isSafeInteger(start)||start<0||start>=t.count)throw Error('Choose a supported nonempty F32/F16/BF16 tensor and valid offset');
 const n=Math.min(MAX,limit,t.count-start),w=WIDTH[t.dtype],d=new DataView(await file.slice(t.offset+start*w,t.offset+(start+n)*w).arrayBuffer()),v=new Float32Array(n);
 const bitCounts=Array(w*8).fill(0);
 for(let i=0;i<n;i++){
  const bits=w===4?d.getUint32(i*w,true):d.getUint16(i*w,true);
  for(let j=0;j<w*8;j++)bitCounts[j]+=(bits>>>j)&1;
  v[i]=t.dtype==='F32'?d.getFloat32(i*w,true):t.dtype==='F16'?half(bits):bf16(bits);
 }
 return {values:v,bitCounts,sourceDtype:t.dtype,start,sourceCount:t.count};
}
function finite(input){const v=Float32Array.from(input);if(!v.length||v.length>MAX||v.some(x=>!Number.isFinite(x)))throw Error('Use 1–65536 finite float32 values');return v}
function distribution(input){const v=finite(input);let min=Infinity,max=-Infinity,sum=0,energy=0,zeros=0;const planes=Array(32).fill(0);
 for(const x of v){min=Math.min(min,x);max=Math.max(max,x);sum+=x;energy+=x*x;zeros+=Number(x===0);const bits=f32bits(x);for(let j=0;j<32;j++)planes[j]+=(bits>>>j)&1}
 const hist=Array(16).fill(0);for(const x of v)hist[max===min?0:Math.min(15,Math.floor(16*(x-min)/(max-min)))]++;
 return {count:v.length,min,max,mean:sum/v.length,rms:Math.sqrt(energy/v.length),zeros,histogram:hist,float32_bit_ones:planes};
}
function pack(input,mode='int4',threshold=.025){
 const v=finite(input);if(!['int4','int8','mixed'].includes(mode)||!Number.isFinite(threshold)||threshold<0||threshold>1)throw Error('Invalid quantization configuration');
 const chunks=[],scales=[],formats=[];let error=0,maxError=0,energy=0,payloadBytes=0,blocks4=0,blocks8=0;
 function encode(block,bits){const qmax=bits===4?7:127;let peak=0;for(const x of block)peak=Math.max(peak,Math.abs(x));const scale=Math.fround(peak?peak/qmax:1)||Math.fround(1e-45);const bytes=new Uint8Array(Math.ceil(block.length*bits/8));for(let i=0;i<block.length;i++){const q=Math.max(-qmax,Math.min(qmax,Math.round(block[i]/scale)));if(bits===8)bytes[i]=q&255;else bytes[i>>1]|=(q&15)<<((i&1)*4)}let e=0,me=0,en=0;for(let i=0;i<block.length;i++){let q=bits===8?bytes[i]:((bytes[i>>1]>>((i&1)*4))&15);if(q>=2**(bits-1))q-=2**bits;const diff=block[i]-q*scale;e+=diff*diff;me=Math.max(me,Math.abs(diff));en+=block[i]*block[i]}return {bytes,scale,e,me,en}}
 for(let start=0;start<v.length;start+=64){const block=v.subarray(start,start+64);let bits=mode==='int8'?8:4;let result=encode(block,bits);if(mode==='mixed'&&result.en>0&&Math.sqrt(result.e/result.en)>threshold){bits=8;result=encode(block,bits)}chunks.push(result.bytes);scales.push(result.scale);formats.push(bits);payloadBytes+=result.bytes.length;error+=result.e;maxError=Math.max(maxError,result.me);energy+=result.en;bits===4?blocks4++:blocks8++}
 const payload=new Uint8Array(payloadBytes);let off=0;for(const c of chunks){payload.set(c,off);off+=c.length}const scaleArray=Float32Array.from(scales),formatArray=Uint8Array.from(formats),totalBytes=payload.byteLength+scaleArray.byteLength+formatArray.byteLength;
 return {payload,scales:scaleArray,formats:formatArray,metrics:{mode,count:v.length,block_size:64,blocks4,blocks8,float32_bytes:v.byteLength,packed_bytes:totalBytes,payload_bytes:payloadBytes,scale_bytes:scaleArray.byteLength,format_bytes:formatArray.byteLength,compression_ratio:v.byteLength/totalBytes,rmse:Math.sqrt(error/v.length),relative_l2:energy?Math.sqrt(error/energy):0,max_error:maxError}};
}
function unpack(p,count){const out=new Float64Array(count);let off=0;for(let b=0;b<p.formats.length;b++){const bits=p.formats[b],n=Math.min(64,count-b*64);for(let i=0;i<n;i++){let q=bits===8?p.payload[off+i]:((p.payload[off+(i>>1)]>>((i&1)*4))&15);if(q>=2**(bits-1))q-=2**bits;out[b*64+i]=q*p.scales[b]}off+=Math.ceil(n*bits/8)}return out}
function sweep(input,threshold=.025){const v=finite(input);return ['int8','int4','mixed'].map(mode=>{const p=pack(v,mode,threshold),restored=unpack(p,v.length);let e=0;for(let i=0;i<v.length;i++)e+=(v[i]-restored[i])**2;const replay=Math.sqrt(e/v.length);return {...p.metrics,decode_rmse:replay,decode_verified:Math.abs(replay-p.metrics.rmse)<=1e-12*Math.max(1,replay)}})}
return {header,sample,distribution,pack,unpack,sweep,half,bf16};
})();
