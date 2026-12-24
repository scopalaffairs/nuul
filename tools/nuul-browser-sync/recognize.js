(function(root) {
  function allowedSource(url) {
    try {
      const u = new URL(url);
      if (u.protocol !== 'https:') return null;
      return u.hostname === 'chatgpt.com' ? 'chatgpt' : u.hostname === 'claude.ai' ? 'claude' : null;
    } catch { return null; }
  }
  function conversation(value, provider) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
    // Explicitly recognized conversation shapes only; ChatGPT serves long chats in pages (messages + page_info). Never capture auth/list responses.
    if (provider === 'chatgpt' && typeof (value.id || value.conversation_id) === 'string' &&
        ((value.mapping && typeof value.mapping === 'object' && !Array.isArray(value.mapping)) || (Array.isArray(value.messages) && value.messages.length))) return value;
    if (provider === 'claude' && typeof value.uuid === 'string' && Array.isArray(value.chat_messages)) return value;
    return null;
  }
  const api = {allowedSource, conversation};
  if (typeof module !== 'undefined') module.exports = api;
  else root.NuulRecognize = api;
})(typeof window === 'undefined' ? {} : window);
