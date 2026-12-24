importScripts('queue.js');
importScripts('recognize.js');
function database() {
  return new Promise((resolve,reject) => {
    const req = indexedDB.open('nuul-sync',2);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains('pending')) req.result.createObjectStore('pending',{keyPath:'id'});
      if (!req.result.objectStoreNames.contains('metadata')) req.result.createObjectStore('metadata',{keyPath:'key'});
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
async function enqueue(id,value) {
  const db=await database();
  try {
    await new Promise((resolve,reject)=>{
      const tx=db.transaction(['pending','metadata'],'readwrite');
      const store=tx.objectStore('pending'), meta=tx.objectStore('metadata');
      const existing=store.get(id);
      existing.onsuccess=()=>{
        if (existing.result) return;
        const counter=meta.get('sequence');
        counter.onsuccess=()=>{
          const sequence=(counter.result?.value || 0)+1;
          store.put({id,value,sequence});meta.put({key:'sequence',value:sequence});
        };
      };
      tx.oncomplete=resolve;tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error);
    });
  } finally {db.close();}
}
async function transaction(mode, operation) {
  const db = await database();
  try {
    return await new Promise((resolve,reject) => {
      const tx = db.transaction('pending',mode);
      const result = operation(tx.objectStore('pending'));
      tx.oncomplete = () => resolve(result?.result);
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error || new Error('aborted'));
    });
  } finally { db.close(); }
}
let running = false;
async function drain() {
  if (running) return;
  const {enabled} = await chrome.storage.local.get('enabled');
  if (!enabled) return;
  running = true;
  try {
    const rows = await transaction('readonly',s=>s.getAll());
    for (const row of NuulQueue.orderedCaptures(rows)) {
      try {
        const receipt = await chrome.runtime.sendNativeMessage('com.scopal.nuul_sync',row.value);
        if (!receipt?.durable) throw new Error('not-durable');
        await transaction('readwrite',s=>s.delete(row.id));
        await chrome.storage.local.set({lastStatus:'Stored; web completeness still unverified',lastSuccess:Date.now()});
      } catch {
        await chrome.storage.local.set({lastStatus:'Pending locally; helper/server unavailable'});
        break;
      }
    }
  } finally { running=false; }
}
chrome.runtime.onMessage.addListener((message,sender,respond) => {
  (async () => {
    if (message.type !== 'capture' || !sender.tab || !sender.url) throw new Error('invalid-source');
    const provider = NuulRecognize.allowedSource(sender.url);
    if (!provider || message.value.provider !== provider) throw new Error('invalid-origin');
    if (!NuulRecognize.conversation(message.value.raw,provider)) throw new Error('unrecognized-shape');
    const data = new TextEncoder().encode(JSON.stringify(message.value));
    if (data.byteLength >48*1024*1024) throw new Error('too-large');
    const hash = await crypto.subtle.digest('SHA-256',data);
    const id = Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('');
    await enqueue(id,message.value);
    respond({queued:true});
    await drain();
  })().catch(()=>respond({queued:false}));
  return true;
});
chrome.alarms.create('retry',{periodInMinutes:1});
chrome.alarms.onAlarm.addListener(drain);
chrome.runtime.onStartup.addListener(drain);
