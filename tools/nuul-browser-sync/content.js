window.addEventListener('message', async event => {
  if (event.source !== window || event.origin !== location.origin || event.data?.nuulSync !== 1) return;
  const {enabled} = await chrome.storage.local.get('enabled');
  if (!enabled) return;
  if (event.data.error) {
    await chrome.storage.local.set({lastStatus:event.data.error});
    return;
  }
  if (typeof event.data.json !== 'string' || event.data.json.length >32*1024*1024) return;
  try {
    const value = JSON.parse(event.data.json);
    const provider = NuulRecognize.allowedSource(location.href);
    if (value.provider !== provider || !NuulRecognize.conversation(value.raw,provider)) return;
    const acknowledgement = await chrome.runtime.sendMessage({type:'capture', value});
    if (acknowledgement?.queued !== true) throw new Error('queue rejected capture');
  } catch {
    await chrome.storage.local.set({lastStatus:'capture-failed; retry needed'});
  }
});
