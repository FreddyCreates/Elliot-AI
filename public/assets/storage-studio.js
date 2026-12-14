/* Device vault, explicit native-file export and opt-in Google Drive cloud snapshots. */
(()=>{"use strict";
const $=id=>document.getElementById(id), S=globalThis.ElliotStorage;
const state=x=>{$("vault-status").textContent=String(x)};
const driveState=x=>{$("vault-drive-state").textContent=String(x)};
const safeName=s=>String(s||"model.bin").replace(/[/\\\\<>:"|?*\x00-\x1f]/g,"_").slice(0,160);
const filesMap=new Map();let driveToken="",tokenExpiry=0,clientId="",driveClient=null,driveBusy=false;
function pass(){const p=$("vault-passphrase").value;if(p.length<12||p.length>500)throw Error("Use a 12–500 character workspace backup passphrase.");return p}
function model(){const id=$("library-model").value||window.elliotBrowser.selected();const m=globalThis.ELLIOT_MODELS[id];if(!m)throw Error("Select an available model");return m}
function controls(busy){for(const id of ["vault-export","vault-restore","vault-drive-backup","vault-drive-list","vault-drive-restore","vault-drive-upload","vault-model-links","vault-model-dir","vault-model-drive"])$(id).disabled=busy}
async function run(action){if(driveBusy)return;driveBusy=true;controls(true);try{await action()}catch(e){state(e?.message||String(e))}finally{driveBusy=false;controls(false);$("vault-passphrase").value=""}}
async function disk(){try{const v=await S.capacity();$("vault-capacity").textContent="Browser storage: "+(v.used_bytes===null?"unknown":(v.used_bytes/1048576).toFixed(1)+" MiB")+" used / "+(v.quota_bytes===null?"unknown":(v.quota_bytes/1048576).toFixed(1)+" MiB quota")+"; "+(v.persistent?"persistent storage granted":"subject to eviction")}catch(e){$("vault-capacity").textContent=e.message}}
disk();
$("vault-model-links").onclick=()=>run(async()=>{
 const info=await S.artifacts(model());const root=$("vault-file-links");root.replaceChildren();
 const p=document.createElement("p");p.textContent="Native files for "+info.repo+" at pinned revision "+info.revision.slice(0,12)+". These are copies, not automatically installed in Elliot.";
 root.append(p);
 for(const f of info.files){const a=document.createElement("a");a.href=f.url;a.target="_blank";a.rel="noopener noreferrer";a.textContent=f.path+(typeof f.bytes==="number"?" · "+(f.bytes/1048576).toFixed(1)+" MiB":"");const div=document.createElement("div");div.append(a);root.append(div)}
 state("File links ready. iPhone: open file link in Safari and Save to Files. Desktop: save files or use Copy to folder.")
});
$("vault-model-dir").onclick=()=>run(async()=>{
 const info=await S.artifacts(model());state("Select a destination folder. Files may be multiple gigabytes.");
 const receipt=await S.writeFolder(info,(n,total)=>state("Saved "+n+" / "+total+" files to device folder"));
 await ElliotResearch.record("model.folder.export",receipt);state("Copied "+receipt.files_written+" actual files to "+receipt.directory+". Keep the directory for later local runtimes.")
});
$("vault-export").onclick=()=>run(async()=>{
 if(!$("vault-privacy-approve").checked)throw Error("Review and approve the backup contents first.");
 const backup=await S.archive(pass());S.download(backup,S.filename());
 state("Encrypted workspace exported to device download destination ("+(backup.size/1024).toFixed(1)+" KiB). Model weights are not included.");$("vault-privacy-approve").checked=false
});
async function restoreBlob(blob){
 if(blob.size>18000000)throw Error("Encrypted backup must be under 18 MB");
 const contents=JSON.parse(await blob.text());const snapshot=await S.decrypt(pass(),contents);
 if(!window.confirm("Replace Elliot's current local workspace records with the decrypted backup? This cannot be undone except using a prior backup."))throw Error("Restore cancelled");
 const result=await S.restore(snapshot);state("Restored "+result.documents+" documents and "+result.runs+" research receipts. Reloading Elliot.");window.location.reload()
}
$("vault-restore").onclick=()=>run(async()=>{
 const f=$("vault-restore-file").files?.[0];if(!f)throw Error("Choose a previously encrypted Elliot backup file");
 await restoreBlob(f)
});
async function config(){try{const r=await fetch("/api/public/storage-config",{cache:"no-store"});if(!r.ok)throw Error("HTTP "+r.status);const v=await r.json();clientId=typeof v.google_drive_client_id==="string"?v.google_drive_client_id:"";driveState(clientId?"Drive OAuth configured. Connection is user-initiated.":"Google Drive needs the operator to set ELLIOT_GOOGLE_DRIVE_CLIENT_ID and authorize this HTTPS origin. Device storage works without it.")}catch(e){driveState("Drive configuration unavailable: "+e.message)}}
const ready=config();
async function gis(){if(window.google?.accounts?.oauth2)return window.google.accounts.oauth2;await new Promise((resolve,reject)=>{const s=document.createElement("script");s.src="https://accounts.google.com/gsi/client";s.async=true;s.onload=resolve;s.onerror=()=>reject(Error("Google Identity Services script unavailable"));document.head.append(s)});if(!window.google?.accounts?.oauth2)throw Error("Google OAuth unavailable");return window.google.accounts.oauth2}
async function connect(){await ready;if(!clientId)throw Error("Google OAuth client ID not configured in Elliot's server environment");if(driveToken&&Date.now()<tokenExpiry)return driveToken;const oauth=await gis();return new Promise((resolve,reject)=>{
 let client;try{client=oauth.initTokenClient({client_id:clientId,scope:"https://www.googleapis.com/auth/drive.file",callback:r=>{
 if(r.error||!r.access_token)return reject(Error(r.error_description||r.error||"Google Drive authorization cancelled"));
 driveToken=r.access_token;tokenExpiry=Date.now()+Math.max(60,Number(r.expires_in||3500)-90)*1000;driveState("Connected to Drive with limited drive.file access. The token is held only in this tab.");resolve(driveToken)
 },error_callback:e=>reject(Error(e.message||"Google login failed"))});client.requestAccessToken({prompt:"consent"})}catch(e){reject(e)}
 })}
$("vault-drive-connect").onclick=()=>run(async()=>{await connect();state("Connected. Choose Back up to Drive or upload files.")});
async function authorized(url,opts={}){if(!driveToken||Date.now()>=tokenExpiry)throw Error("Reconnect Google Drive (access token expired)");const headers=new Headers(opts.headers||{});headers.set("Authorization","Bearer "+driveToken);const r=await fetch(url,{...opts,headers,cache:"no-store"});if(r.status===401){driveToken="";throw Error("Drive access expired. Reconnect.")}return r}
async function upload(blob,filename,mode){
 if(!(blob instanceof Blob)||blob.size===0)throw Error("Cannot upload empty file");
 const mime=blob.type||"application/octet-stream",meta={name:safeName(filename),mimeType:mime,description:"Elliot "+mode+" · explicit user upload"};
 const session=await authorized("https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=id,name,mimeType,size,webViewLink",{
 method:"POST",headers:{"Content-Type":"application/json; charset=UTF-8","X-Upload-Content-Type":mime,"X-Upload-Content-Length":String(blob.size)},body:JSON.stringify(meta)});
 if(!session.ok)throw Error("Drive upload session refused: HTTP "+session.status);
 const location=session.headers.get("Location");if(!location||!/^https:\/\/(?:www\.googleapis\.com|content\.googleapis\.com|.*\.googleusercontent\.com)\//.test(location))throw Error("Drive upload session did not provide an accessible trusted Location header; check browser CORS");
 let offset=0;const part=8*1024*1024;
 while(offset<blob.size){
  const end=Math.min(blob.size,offset+part);
  const r=await authorized(location,{method:"PUT",headers:{"Content-Type":mime,"Content-Range":"bytes "+offset+"-"+(end-1)+"/"+blob.size},body:blob.slice(offset,end)});
  if(r.status===200||r.status===201){const result=await r.json();state("Uploaded "+filename+" to Drive ("+blob.size+" bytes).");return result}
  if(r.status!==308)throw Error("Drive upload failed at byte "+offset+" (HTTP "+r.status+")");
  const range=r.headers.get("Range");const match=/bytes=0-(\d+)/.exec(range||"");
  offset=match?Number(match[1])+1:end;
  if(offset>end)throw Error("Invalid resumable upload offset");
  state("Drive uploading "+filename+": "+Math.floor(offset/blob.size*100)+"%")
 }
 throw Error("Upload did not receive a completed Drive file response");
}
$("vault-drive-backup").onclick=()=>run(async()=>{
 if(!$("vault-privacy-approve").checked)throw Error("Explicitly approve encrypted workspace upload");
 await connect();const encrypted=await S.archive(pass());
 const file=await upload(encrypted,S.filename(),"encrypted workspace snapshot");
 $("vault-privacy-approve").checked=false;state("Encrypted workspace backup saved to Drive: "+file.name+" ("+file.id+").")
});
$("vault-drive-upload").onclick=()=>run(async()=>{
 const chosen=[...$("vault-drive-files").files||[]];if(!chosen.length)throw Error("Select model files or agent artifacts from your device first");
 if(chosen.length>20)throw Error("Upload at most 20 files per batch");await connect();
 const done=[];for(const file of chosen){const remote=await upload(file,file.name,"model/agent file");done.push({id:remote.id,name:remote.name,bytes:file.size})}
 await ElliotResearch.record("drive.file.upload",{files:done,scope:"explicit user-selected Files; not browser-cached model weights"});
 state("Uploaded "+done.length+" selected files to Drive. Model cache is unaffected.")
});
/* Streams 8 MiB parts from Hugging Face directly to the user's Drive.
 * No whole-model buffer and no private user file stored on Elliot's server.
 * Requires HTTP Range/CORS support from the model host and Drive upload host. */
async function transferRemoteFile(file,prefix){
 if(!Number.isSafeInteger(file.bytes)||file.bytes<=0)throw Error('Hugging Face did not report a safe size for '+file.path+'. Save to Files and upload manually.');
 if(file.bytes>12*1024**3)throw Error('Individual model artifact exceeds 12 GiB transfer limit');
 const mime='application/octet-stream';
 const name=safeName(prefix+'__'+file.path.replaceAll('/','__'));
 const session=await authorized('https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=id,name,size',{
   method:'POST',headers:{'Content-Type':'application/json; charset=UTF-8','X-Upload-Content-Type':mime,'X-Upload-Content-Length':String(file.bytes)},
   body:JSON.stringify({name,mimeType:mime,description:'Elliot user-approved Hugging Face model artifact: '+file.path})
 });
 if(!session.ok)throw Error('Google Drive upload session failed HTTP '+session.status);
 const location=session.headers.get('Location');
 if(!location||!/^https:\/\/(?:www\.googleapis\.com|content\.googleapis\.com|[A-Za-z0-9.-]+\.googleusercontent\.com)\//.test(location))throw Error('Trusted Drive resumable Location not exposed by CORS');
 let offset=0;
 const chunk=8*1024*1024;
 while(offset<file.bytes){
   const end=Math.min(file.bytes,offset+chunk);
   const source=await fetch(file.url,{headers:{Range:'bytes='+offset+'-'+(end-1)},cache:'no-store',credentials:'omit'});
   if(source.status!==206){try{await source.body?.cancel()}catch{}throw Error('Model host did not honor byte-range download (HTTP '+source.status+'). Use Files export.')}
   const contentRange=source.headers.get('Content-Range')||'';
   if(!contentRange.startsWith('bytes '+offset+'-'+(end-1)+'/')){try{await source.body?.cancel()}catch{}throw Error('Model host returned unexpected byte range');}
   const bytes=await source.arrayBuffer();
   if(bytes.byteLength!==end-offset)throw Error('Short model chunk from Hugging Face');
   const response=await authorized(location,{
     method:'PUT',headers:{'Content-Type':mime,'Content-Range':'bytes '+offset+'-'+(end-1)+'/'+file.bytes},
     body:bytes
   });
   if(response.status===200||response.status===201)return await response.json();
   if(response.status!==308)throw Error('Drive rejected model part HTTP '+response.status);
   const got=/^bytes=0-(\d+)$/.exec(response.headers.get('Range')||'');
   if(!got||Number(got[1])+1!==end)throw Error('Drive acknowledgement mismatch; retry from Files');
   offset=end;
   state('Sending '+file.path+' to Drive: '+Math.floor(100*offset/file.bytes)+'%');
 }
 throw Error('No Drive completion response for '+file.path);
}
$('vault-model-drive').onclick=()=>run(async()=>{
 const bundle=await S.artifacts(model());
 const bytes=bundle.files.reduce((sum,f)=>sum+(Number.isSafeInteger(f.bytes)?f.bytes:0),0);
 if(bundle.files.some(f=>!Number.isSafeInteger(f.bytes)||f.bytes<=0))throw Error('Unknown model file sizes. Use Save to Files and manual Drive upload instead.');
 if(bytes>20*1024**3)throw Error('Selected model package exceeds 20 GiB transfer limit');
 if(!window.confirm('Transfer '+bundle.files.length+' selected model files ('+(bytes/1024**3).toFixed(2)+' GiB) from Hugging Face to your Google Drive? This uses your bandwidth, storage and Drive API quota.'))throw Error('Transfer cancelled');
 await connect();
 const prefix='elliot-model-'+bundle.repo.split('/')[1]+'-'+bundle.revision.slice(0,12);
 const done=[];
 for(const file of bundle.files){
   const record=await transferRemoteFile(file,prefix);
   done.push({id:record.id,name:record.name,bytes:file.bytes,path:file.path});
 }
 await ElliotResearch.record('model.drive.transfer',{repo:bundle.repo,revision:bundle.revision,files:done,at:new Date().toISOString()});
 state('Uploaded '+done.length+' actual model files directly to Drive. This does not populate the browser inference cache.');
});

async function listBackups(){
 await connect();const q="name contains 'elliot-workspace-' and trashed = false";
 const r=await authorized("https://www.googleapis.com/drive/v3/files?"+new URLSearchParams({q,fields:"nextPageToken,files(id,name,mimeType,size,createdTime)",page_size:"100",pageSize:"100"}));
 if(!r.ok)throw Error("Drive listing failed HTTP "+r.status);
 const data=await r.json();const rows=(data.files||[]).filter(x=>/^elliot-workspace-.*\.encrypted\.json$/.test(x.name));
 filesMap.clear();const s=$("vault-drive-saved");s.replaceChildren();
 for(const file of rows){filesMap.set(file.id,file);s.add(new Option(file.name+" · "+(Number(file.size||0)/1024).toFixed(1)+" KiB",file.id))}
 state(rows.length+" encrypted Elliot backups accessible to this app in Drive.");return rows
}
$("vault-drive-list").onclick=()=>run(listBackups);
$("vault-drive-restore").onclick=()=>run(async()=>{
 const file=filesMap.get($("vault-drive-saved").value);if(!file)throw Error("Choose a Drive backup from the list");
 const r=await authorized("https://www.googleapis.com/drive/v3/files/"+encodeURIComponent(file.id)+"?alt=media");
 if(!r.ok)throw Error("Drive download failed HTTP "+r.status);
 const blob=await r.blob();await restoreBlob(blob)
});
})();
