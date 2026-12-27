(() => {
  let ui = (window.CT_GET_LOCALE && window.CT_GET_LOCALE('en-IN'))
    || (window.CT_I18N && window.CT_I18N['en-IN']) || {};

  function setLocale(lang) {
    if (!lang) return;
    const dict = (window.CT_GET_LOCALE && window.CT_GET_LOCALE(lang))
      || (window.CT_I18N && window.CT_I18N['en-IN']);
    if (dict) {
      ui = dict;
      if (dict.htmlLang) document.documentElement.lang = dict.htmlLang;
    }
  }

  function applyComposerLabels() {
    const set = (id, key, fb) => {
      const el = document.getElementById(id);
      if (el) el.textContent = get(key, fb);
    };
    set('atSubtitle', 'atSubtitle', 'Record or type a voice message in your language. Your callee hears it in their language, taps to talk back, and you get the reply in voice + text.');
    set('fromLangLabel', 'atFromLabel', 'From (your language)');
    set('toLangLabel', 'atToLabel', 'To (their language)');
  }

  const initParams = new URLSearchParams(location.search);
  if (initParams.get('for') === 'callee' && initParams.get('lang')) {
    setLocale(initParams.get('lang').trim());
  } else if (initParams.get('lang')) {
    setLocale(initParams.get('lang').trim());
  }
  applyComposerLabels();

  function get(key, fallback) {
    return (ui && ui[key]) || fallback;
  }

  function applyRecipientLocale(msg) {
    setLocale(msg && msg.lang_b);
    const setText = (id, key, fb) => {
      const el = document.getElementById(id);
      if (el) el.textContent = get(key, fb);
    };
    const setAria = (id, key, fb) => {
      const el = document.getElementById(id);
      if (el) el.setAttribute('aria-label', get(key, fb));
    };

    const replied = msg && msg.status === 'replied';
    setText('detailBadge', replied ? 'atReplied' : 'atWaitingReply', replied ? 'Replied' : 'Waiting for reply');
    setText('outAiVoiceBadge', 'aiVoice', 'AI voice');
    setAria('outAiVoiceBadge', 'aiVoice', 'AI voice');
    setText('replyAiVoiceBadge', 'aiVoice', 'AI voice');
    setAria('replyAiVoiceBadge', 'aiVoice', 'AI voice');
    setAria('outAudio', 'atPlayMsg', 'Play message');
    setAria('replyAudio', 'atPlayMsg', 'Play message');
    setText('copyShare', 'atCopyLink', 'Copy Callee Link');
    setText('deleteMsgBtn', 'atDelete', 'Delete');
    setAria('deleteMsgBtn', 'atDelete', 'Delete');
    setText('replyHeading', 'atTalkBack', 'Talk back (Callee reply)');
    setText('replyLabel', 'atReplyLabel', 'Your reply (or record voice below)');
    const replyInput = document.getElementById('replyText');
    if (replyInput) replyInput.placeholder = get('atReplyPlaceholder', 'Type reply or record below');
    setText('recReplyBtn', 'atRecordReply', 'Record Reply');
    setText('sendReplyBtn', 'atSendReply', 'Send Reply');
  }

  window.CT_AUTOTALK_I18N = {
    applyRecipient: applyRecipientLocale,
    get,
  };
})();
