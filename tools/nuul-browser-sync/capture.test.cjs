const test = require('node:test');
const assert = require('node:assert/strict');
const {conversation,allowedSource} = require('./recognize.js');
test('rejects auth and unrelated responses', () => {
  assert.equal(conversation({accessToken:'secret'},'chatgpt'),null);
  assert.equal(conversation({items:[{id:'x',title:'preview'}]},'chatgpt'),null);
});
test('only own provider origins and full conversation shapes are accepted', () => {
  assert.equal(allowedSource('https://chatgpt.com/c/abc'),'chatgpt');
  assert.equal(allowedSource('https://chatgpt.com.evil.example/c/abc'),null);
  assert.equal(allowedSource('https://claude.ai/chat/abc'),'claude');
  assert.equal(conversation({id:'c1',mapping:{a:{message:null}}},'chatgpt').id,'c1');
  assert.equal(conversation({conversation_id:'c3',messages:[{id:'m1'}],page_info:{}},'chatgpt').conversation_id,'c3');
  assert.equal(conversation({conversation_id:'c3',messages:[]},'chatgpt'),null);
  assert.equal(conversation({uuid:'c2',chat_messages:[]},'claude').uuid,'c2');
});
test('provider shape cannot cross origins', () => {
  assert.equal(conversation({uuid:'c2',chat_messages:[]},'chatgpt'),null);
});
const vm = require('node:vm');
const fs = require('node:fs');
test('offline replay uses persisted capture sequence instead of hash order', () => {
  const {orderedCaptures} = require('./queue.js');
  const rows=[{id:'000',sequence:2,value:'new'},{id:'zzz',sequence:1,value:'old'}];
  assert.deepEqual(orderedCaptures(rows).map(x=>x.value),['old','new']);
});
test('content collector reports rejected durable-queue acknowledgement', async () => {
  let listener, saved;
  const win={addEventListener:(name,handler)=>listener=handler};
  const context={window:win,location:{origin:'https://chatgpt.com',href:'https://chatgpt.com/c/c1'},
    chrome:{storage:{local:{get:async()=>({enabled:true}),set:async value=>saved=value}},runtime:{sendMessage:async()=>({queued:false})}}};
  vm.runInNewContext(fs.readFileSync(__dirname+'/content.js','utf8'),context);
  await listener({source:win,origin:'https://chatgpt.com',data:{nuulSync:1,json:JSON.stringify({provider:'chatgpt',raw:{id:'c1',mapping:{}}})}});
  assert.equal(saved.lastStatus,'capture-failed; retry needed');
});

test('every script the manifest and worker load ends in .js; Chromium silently drops others', () => {
  const manifest = require('./manifest.json');
  const worker = require('fs').readFileSync(__dirname+'/'+manifest.background.service_worker,'utf8');
  const imported = [...worker.matchAll(/importScripts\('([^']+)'\)/g)].map(m=>m[1]);
  const files = [manifest.background.service_worker,...imported,...manifest.content_scripts.flatMap(c=>c.js)];
  assert.deepEqual(files.filter(f=>!f.endsWith('.js')),[]);
});

test('no script is listed for two worlds; Chromium injects it into the first one only', () => {
  const files = require('./manifest.json').content_scripts.flatMap(c=>c.js);
  assert.deepEqual(files,[...new Set(files)]);
});
