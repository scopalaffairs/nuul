(() => {
  const recognize = window.NuulRecognize;
  const provider = recognize.allowedSource(location.href);
  if (!provider) return;
  function observed(value) {
    const raw = recognize.conversation(value, provider);
    if (!raw) return;
    const json = JSON.stringify({provider, raw});
    if (json.length > 32*1024*1024) {
      window.postMessage({nuulSync:1, error:'conversation-too-large'}, location.origin);
      return;
    }
    window.postMessage({nuulSync:1, json}, location.origin);
  }
  const originalFetch = window.fetch;
  window.fetch = async function(...args) {
    const response = await originalFetch.apply(this,args);
    if (response.ok && /application\/json/i.test(response.headers.get('content-type') || '')) {
      response.clone().text().then(text => {
        if (text.length <= 32*1024*1024) {
          try { observed(JSON.parse(text)); } catch {}
        }
      }).catch(() => {});
    }
    return response;
  };
  const originalSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function(...args) {
    this.addEventListener('load', () => {
      try {
        if (this.status >=200 && this.status <300 && /application\/json/i.test(this.getResponseHeader('content-type') || '')) {
          if (this.responseType === 'json') observed(this.response);
          else if ((!this.responseType || this.responseType === 'text') && this.responseText.length <=32*1024*1024) observed(JSON.parse(this.responseText));
        }
      } catch {}
    }, {once:true});
    return originalSend.apply(this,args);
  };
})();
