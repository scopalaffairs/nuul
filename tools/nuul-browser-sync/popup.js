(async () => {
  const values = await chrome.storage.local.get(['enabled','lastStatus']);
  document.querySelector('#enabled').checked = !!values.enabled;
  document.querySelector('#status').textContent = values.lastStatus || 'Noch keine Erfassung bestätigt';
  document.querySelector('#enabled').addEventListener('change',async event => {
    await chrome.storage.local.set({enabled:event.target.checked});
    document.querySelector('#status').textContent = event.target.checked ? 'Aktiv; Seiten neu laden. Abnahmetest steht aus.' : 'Pausiert';
  });
})();
