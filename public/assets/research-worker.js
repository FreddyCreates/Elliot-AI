/* Disposable local numerical worker. No network or model/provider credentials. */
importScripts('/assets/atomic-lab.js','/assets/layer-research.js');
self.onmessage=e=>{try{const {values,cols,target,activations}=e.data;const start=performance.now();const result=ElliotLayerResearch.run(values,cols,target,activations);self.postMessage({result,elapsed_ms:performance.now()-start})}catch(err){self.postMessage({error:String(err.message||err).slice(0,300)})}};
