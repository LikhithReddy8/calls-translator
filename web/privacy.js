(() => {
  const el = document.getElementById('privacySummary');
  if (!el) return;
  const params = new URLSearchParams(location.search);
  const rawLang = (params.get('lang') || '').trim();
  if (!rawLang) return;
  const dict = (window.CT_GET_LOCALE && window.CT_GET_LOCALE(rawLang))
    || (window.CT_I18N && window.CT_I18N['en-IN']);
  if (!dict) return;
  if (dict.htmlLang) document.documentElement.lang = dict.htmlLang;
  el.textContent = dict.privacySummary
    || 'Your call audio and text go to Sarvam AI for live translation; a ~6-second clip of your voice is sent only if you tap Yes to use your own voice. Live call audio and voice samples stay in memory only and are never saved to disk; saved memories and messages are stored on this server, linked to your device, and only your device can delete them. Tap Don\'t use my voice or hang up to clear your voice sample, and use Delete on any memory or message to remove it.';
  el.classList.remove('hidden');
})();
