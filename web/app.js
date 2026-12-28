(() => {
  const TARGET_RATE = 16000;
  const FRAME_SAMPLES = 320; // 20 ms at 16 kHz
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const params = new URLSearchParams(location.search);
  const parts = location.pathname.split('/').filter(Boolean);
  const roomId = parts[1] || '';
  const role = params.get('role') || 'caller';
  const rawPeerParam = (params.get('peer') || '').trim();
  const explicitLangParam = (params.get('lang') || '').trim();

  const $ = (id) => document.getElementById(id);
  let ws = null;
  let stream = null;
  let capCtx = null;
  let processor = null;
  let source = null;
  let playCtx = null;
  let ringCtx = null;
  let ringTimer = null;
  let ringActive = false;
  let greetingPlayed = false;
  let calleeLangCode = explicitLangParam || 'en-IN';
  let wakeLock = null;
  let callActive = false;
  let peerEverJoined = false;
  let peerPresentKnown = false;
  let peerPresent = false;
  let ownVoiceAnswered = false;
  let roomLangs = null;
  let nextPlayTime = 0;
  let activeSources = [];
  let currentLineChunks = [];
  let lastLineChunks = [];
  let replaying = false;
  let replayResumeTimer = null;
  let gateMode = 'aec+gate';
  let inTurnHangover = false;
  let turnCueTimer = null;
  let lastServerState = null;
  let resumeCheckTimer = null;
  let muted = false;
  let pcmRemainder = new Int16Array(0);
  let timerId = null;
  let pingId = null;
  let callStartedAt = 0;
  let intentionalClose = false;
  let reconnectAttempts = 0;
  let reconnectTimer = null;
  let connectTimer = null;
  let noAnswerTimer = null;
  let targets = { direct: 500, translate: 800, tts_ttfa: 120 };
  let slowVoiceEnabled = false;
  let peerOwnVoiceActive = false;
  let myOwnVoiceMsg = null;
  let peerOwnVoiceMsg = null;
  let ui = (window.CT_GET_LOCALE && window.CT_GET_LOCALE('en-IN')) || (window.CT_I18N && window.CT_I18N['en-IN']) || {};
  let peerDisplayName = rawPeerParam || (role === 'caller' ? (ui.guestDefault || 'Guest') : (ui.callerDefault || 'Caller'));

  function formatCallingText(template, name) {
    return String(template || '{name} is calling you').replace('{name}', name);
  }

  function refreshPeerIdentity() {
    peerDisplayName = rawPeerParam || (role === 'caller' ? (ui.guestDefault || 'Guest') : (ui.callerDefault || 'Caller'));
    if ($('peerName')) $('peerName').textContent = peerDisplayName;
    if ($('avatarRing')) $('avatarRing').textContent = rawPeerParam ? (peerDisplayName[0] || 'C').toUpperCase() : '☎';
    if ($('incomingAvatar')) $('incomingAvatar').textContent = rawPeerParam ? (peerDisplayName[0] || 'C').toUpperCase() : '☎';
    if ($('incomingTitle')) {
      $('incomingTitle').textContent = (!rawPeerParam && role === 'callee')
        ? (ui.incomingNoName || 'You have a call')
        : formatCallingText(ui.callingYou, peerDisplayName);
    }
  }

  function applyLocale(langCode) {
    const dict = (window.CT_GET_LOCALE && window.CT_GET_LOCALE(langCode))
      || (window.CT_I18N && window.CT_I18N[langCode])
      || (window.CT_I18N && window.CT_I18N['en-IN']);
    if (!dict) return;
    ui = dict;
    if (langCode && langCode !== 'unknown' && langCode !== 'auto') {
      calleeLangCode = langCode;
    }
    if (dict.htmlLang) document.documentElement.lang = dict.htmlLang;
    if (dict.pageTitle) document.title = dict.pageTitle;

    const effectiveLang = langCode && langCode !== 'unknown' && langCode !== 'auto' ? langCode : (calleeLangCode || 'en-IN');
    const homeLink = $('homeLink');
    if (homeLink) {
      homeLink.textContent = ui.home;
      homeLink.setAttribute('aria-label', ui.backAria || ui.home);
      if (role === 'callee') homeLink.classList.add('hidden');
    }
    if ($('declinedHomeBtn')) {
      if (role === 'callee') {
        $('declinedHomeBtn').textContent = ui.memTitle || ui.home;
        $('declinedHomeBtn').setAttribute('href', `/memories?lang=${encodeURIComponent(effectiveLang)}`);
      } else {
        $('declinedHomeBtn').textContent = ui.home;
      }
    }
    if ($('latencyChip')) $('latencyChip').setAttribute('aria-label', ui.latencyAria || 'Latency');
    if ($('callTimer')) $('callTimer').setAttribute('aria-label', ui.timerAria || 'Call duration');
    if ($('devStatsToggle')) {
      $('devStatsToggle').textContent = ui.devStats || 'Dev stats';
      $('devStatsToggle').setAttribute('aria-label', ui.devStatsAria || ui.devStats || 'Dev stats');
    }
    if ($('joinBtn')) $('joinBtn').textContent = ui.start;
    if ($('muteLabel')) $('muteLabel').textContent = muted ? ui.unmute : ui.mute;
    if ($('muteBtn')) $('muteBtn').setAttribute('aria-label', muted ? (ui.unmuteAria || ui.unmute) : (ui.muteAria || ui.mute));
    if ($('endLabel')) $('endLabel').textContent = ui.end;
    if ($('hangupBtn')) $('hangupBtn').setAttribute('aria-label', ui.endAria || ui.end);
    if ($('memoryBtn')) {
      $('memoryBtn').textContent = ui.saveMemory;
      if (role === 'callee') {
        const effectiveLang = langCode && langCode !== 'unknown' && langCode !== 'auto' ? langCode : (calleeLangCode || 'en-IN');
        $('memoryBtn').setAttribute('href', `/memories?lang=${encodeURIComponent(effectiveLang)}`);
      }
    }
    if ($('emptyHint')) $('emptyHint').textContent = callActive ? (ui.hintJoined || ui.hint) : ui.hint;
    if ($('peerLang') && $('peerLang').dataset.resolved !== '1') {
      $('peerLang').textContent = ui.translatedCall || 'Translated call';
    }
    if ($('stateText') && !callActive) {
      $('stateText').textContent = ui.ready || 'Ready to join';
    }
    // Incoming call screen strings
    if ($('incomingEyebrow')) $('incomingEyebrow').textContent = ui.incomingCall || 'Incoming call';
    if ($('incomingSub')) $('incomingSub').textContent = ui.incomingHint || 'Tap green to answer and just speak normally.';
    if ($('answerLabel')) $('answerLabel').textContent = ui.answer || 'Answer';
    if ($('declineLabel')) $('declineLabel').textContent = ui.decline || 'Decline';
    if ($('answerBtn')) $('answerBtn').setAttribute('aria-label', ui.answerAria || ui.answer || 'Answer');
    if ($('declineBtn')) $('declineBtn').setAttribute('aria-label', ui.declineAria || ui.decline || 'Decline');
    if ($('declinedTitle')) $('declinedTitle').textContent = ui.callDeclined || 'Call declined';
    if ($('declinedHint')) $('declinedHint').textContent = ui.declinedHint || '';
    // Mobile/mic help strings
    if ($('iosSilentHint')) $('iosSilentHint').textContent = ui.iosSilentHint || '';
    if ($('audioRouteHint')) $('audioRouteHint').textContent = ui.audioRouteHint || '';
    if ($('micHelpTitle')) $('micHelpTitle').textContent = ui.micBlockedTitle || '';
    if ($('micHelpDesc')) $('micHelpDesc').textContent = ui.micBlockedDesc || '';
    if ($('micIosTip')) $('micIosTip').textContent = ui.micIosTip || '';
    if ($('micAndroidTip')) $('micAndroidTip').textContent = ui.micAndroidTip || '';
    if ($('micHttpsTip')) $('micHttpsTip').textContent = ui.micHttpsTip || '';
    if ($('retryMicBtn')) $('retryMicBtn').textContent = ui.retryMic || '';
    if ($('captions')) $('captions').setAttribute('aria-label', ui.captionsAria || 'Call captions');
    if ($('ownVoiceAskText')) $('ownVoiceAskText').textContent = ui.ownVoiceAsk || 'Speak your translation in your own voice? After a few seconds of you talking, a short clip of your voice is sent to Sarvam to make an AI copy for this call only. It is deleted when the call ends.';
    if ($('ownVoiceYes')) $('ownVoiceYes').textContent = ui.ownVoiceYes || 'Yes, use my voice';
    if ($('ownVoiceNo')) $('ownVoiceNo').textContent = ui.ownVoiceNo || 'No, use a standard voice';
    if ($('ownVoiceOff')) $('ownVoiceOff').textContent = ui.ownVoiceOff || "Don't use my voice";
    if ($('romanToggle')) $('romanToggle').textContent = ui.romanToggle || 'Show in English letters';
    if ($('slowVoiceToggle')) $('slowVoiceToggle').textContent = ui.slowVoiceToggle || 'Slower, clearer voice';
    if ($('slowVoiceCloneNote')) $('slowVoiceCloneNote').textContent = ui.slowVoiceCloneNote || 'Slower voice uses a standard voice, not their own.';
    // Callee (often an elder on speakerphone) never sees this: an accidental tap would let echo through.
    if ($('gateToggleRow') && role === 'callee') $('gateToggleRow').classList.add('hidden');
    if ($('gateToggleText')) $('gateToggleText').textContent = ui.echoGateLabel || 'Using headphones? Turn off to talk over the translation.';
    if ($('gateToggle')) $('gateToggle').setAttribute('aria-label', ui.echoGateLabel || 'Using headphones? Turn off to talk over the translation.');
    if ($('replayBtn')) {
      $('replayBtn').textContent = ui.sayAgain || '↻ Say that again';
      $('replayBtn').setAttribute('aria-label', ui.sayAgainAria || ui.sayAgain || 'Say that again');
    }
    if ($('resumeAudioBtn')) {
      $('resumeAudioBtn').textContent = ui.tapToResume || '🔊 Tap to hear the call';
      $('resumeAudioBtn').setAttribute('aria-label', (ui.tapToResume || 'Tap to hear the call').replace(/^🔊\s*/u, ''));
    }
    if ($('privacyLink')) {
      $('privacyLink').textContent = ui.privacyLink || 'Privacy';
      $('privacyLink').setAttribute('href', `/privacy?lang=${encodeURIComponent(effectiveLang)}`);
    }
    if ($('peerLeftText')) $('peerLeftText').textContent = ui.peerLeft || 'The other person left the call.';
    if ($('peerLeftHangupBtn')) $('peerLeftHangupBtn').textContent = ui.peerLeftHangup || 'End call';
    if ($('peerDeclinedText')) $('peerDeclinedText').textContent = ui.peerDeclined || 'They could not take the call right now.';
    if ($('callAgainBtn')) $('callAgainBtn').textContent = ui.callAgain || 'Call again';
    if ($('callAgainCopyBtn')) $('callAgainCopyBtn').textContent = ui.copyLink || 'Copy link';
    if ($('callAgainShareBtn')) $('callAgainShareBtn').textContent = ui.shareLink || 'Share';
    if ($('noAnswerText') && ui.noAnswerYet) $('noAnswerText').textContent = ui.noAnswerYet;
    if ($('noAnswerShareBtn') && ui.sendLinkAgain) $('noAnswerShareBtn').textContent = ui.sendLinkAgain;
    if ($('callAgainJoinBtn')) $('callAgainJoinBtn').textContent = ui.joinNewCall || 'Join new call';
    if ($('afterCallHomeBtn')) {
      $('afterCallHomeBtn').textContent = ui.goHome || '← Back to home';
      if (role === 'callee') {
        // The callee has no localized home page, so this goes to their memories; label it honestly.
        if (ui.memTitle) $('afterCallHomeBtn').textContent = ui.memTitle;
        $('afterCallHomeBtn').setAttribute('href', `/memories?lang=${encodeURIComponent(effectiveLang)}`);
      }
    }
    if (myOwnVoiceMsg) renderOwnVoiceNote(myOwnVoiceMsg);
    if (peerOwnVoiceMsg) renderOwnVoiceNote(peerOwnVoiceMsg);
    updateAiVoiceBadge();
    refreshPeerIdentity();
  }

  function setIncomingVisible(visible) {
    const incoming = $('incomingCallScreen');
    const hero = $('callHero');
    const captions = $('captions');
    const aiRow = $('aiVoiceBadge') ? $('aiVoiceBadge').parentElement : null;
    const controls = $('callControls');
    const chip = $('latencyChip');
    if (incoming) incoming.classList.toggle('hidden', !visible);
    if (hero) hero.classList.toggle('hidden', visible);
    if (captions) captions.classList.toggle('hidden', visible);
    if (aiRow) aiRow.classList.toggle('hidden', visible);
    if (controls) controls.classList.toggle('hidden', visible);
    if (chip) chip.classList.toggle('hidden', visible);
  }

  function setDeclinedVisible(visible) {
    const dec = $('declinedScreen');
    const incoming = $('incomingCallScreen');
    const hero = $('callHero');
    const captions = $('captions');
    const controls = $('callControls');
    if (dec) dec.classList.toggle('hidden', !visible);
    if (visible) {
      if (incoming) incoming.classList.add('hidden');
      if (hero) hero.classList.add('hidden');
      if (captions) captions.classList.add('hidden');
      if (controls) controls.classList.add('hidden');
    }
  }

  function playRingBurst() {
    if (!ringActive || !AudioCtx) return;
    try {
      if (!ringCtx) ringCtx = new AudioCtx();
      if (ringCtx.state === 'suspended') {
        ringCtx.resume().catch(() => {});
        return;
      }
      const now = ringCtx.currentTime;
      const tones = [
        { freq: 523.25, offset: 0.0, dur: 0.22 },   // C5
        { freq: 659.25, offset: 0.24, dur: 0.28 },  // E5
      ];
      for (const t of tones) {
        const osc = ringCtx.createOscillator();
        const gain = ringCtx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(t.freq, now + t.offset);
        gain.gain.setValueAtTime(0.0001, now + t.offset);
        gain.gain.exponentialRampToValueAtTime(0.08, now + t.offset + 0.03);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + t.offset + t.dur);
        osc.connect(gain);
        gain.connect(ringCtx.destination);
        osc.start(now + t.offset);
        osc.stop(now + t.offset + t.dur + 0.04);
      }
    } catch (_) {}
  }

  function startRingtone() {
    if (ringActive || !AudioCtx) return;
    ringActive = true;
    playRingBurst();
    ringTimer = setInterval(playRingBurst, 2800);
  }

  function stopRingtone() {
    ringActive = false;
    if (ringTimer) {
      clearInterval(ringTimer);
      ringTimer = null;
    }
    if (ringCtx) {
      ringCtx.close().catch(() => {});
      ringCtx = null;
    }
  }

  async function playCachedGreetingOnce() {
    if (role !== 'callee' || greetingPlayed) return;
    greetingPlayed = true;
    const lang = (calleeLangCode && calleeLangCode !== 'unknown' && calleeLangCode !== 'auto') ? calleeLangCode : 'en-IN';
    try {
      const resp = await fetch(`/api/greeting/${encodeURIComponent(lang)}`);
      if (!resp.ok) return;
      const buf = await resp.arrayBuffer();
      ensurePlayCtx();
      if (!playCtx || !playCtx.decodeAudioData) return;
      const audioBuf = await playCtx.decodeAudioData(buf.slice(0));
      const node = playCtx.createBufferSource();
      node.buffer = audioBuf;
      node.connect(playCtx.destination);
      const startAt = Math.max(playCtx.currentTime + 0.02, nextPlayTime);
      node.start(startAt);
      nextPlayTime = startAt + audioBuf.duration;
      activeSources.push(node);
      node.onended = () => { activeSources = activeSources.filter((s) => s !== node); };
    } catch (_) {}
  }

  if (role === 'callee') {
    document.body.classList.add('callee-a11y');
    applyLocale(explicitLangParam || 'en-IN');
    setIncomingVisible(true);
    startRingtone();
    // Unlock ringtone gently on first non-button touch if autoplay suspended it.
    document.addEventListener('pointerdown', () => {
      if (ringActive && ringCtx && ringCtx.state === 'suspended') {
        ringCtx.resume().then(playRingBurst).catch(() => {});
      }
    }, { once: true });
    if (roomId && !explicitLangParam) {
      fetch(`/api/rooms/${encodeURIComponent(roomId)}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((info) => {
          if (info && info.lang_b && info.lang_b !== 'unknown') {
            applyLocale(info.lang_b);
          }
        })
        .catch(() => {});
    }
  } else {
    applyLocale(explicitLangParam || 'en-IN');
  }

  if (isIOS && $('iosSilentHint')) {
    $('iosSilentHint').classList.remove('hidden');
  }

  function showToast(msg) {
    const el = $('toast');
    el.textContent = msg;
    el.classList.remove('hidden');
  }

  function setStatus(label, mode) {
    $('stateText').textContent = label;
    const dot = $('statusDot');
    const avatar = $('avatarRing');
    dot.className = 'dot';
    avatar.className = 'avatar';
    if (mode === 'live') {
      dot.classList.add('live');
      avatar.classList.add('listening');
    } else if (mode === 'speaking') {
      dot.classList.add('speaking');
      avatar.classList.add('speaking');
    } else if (mode === 'muted') {
      dot.classList.add('muted');
    }
  }

  function startTimer() {
    callStartedAt = Date.now();
    if (timerId) clearInterval(timerId);
    timerId = setInterval(() => {
      const sec = Math.floor((Date.now() - callStartedAt) / 1000);
      const mm = String(Math.floor(sec / 60)).padStart(2, '0');
      const ss = String(sec % 60).padStart(2, '0');
      $('callTimer').textContent = `${mm}:${ss}`;
    }, 1000);
  }

  function stopTimer() {
    if (timerId) { clearInterval(timerId); timerId = null; }
  }

  function downsampleToInt16(float32, inRate, outRate) {
    if (inRate === outRate) {
      const out = new Int16Array(float32.length);
      for (let i = 0; i < float32.length; i++) {
        const s = Math.max(-1, Math.min(1, float32[i]));
        out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }
      return out;
    }
    const ratio = inRate / outRate;
    const len = Math.round(float32.length / ratio);
    const out = new Int16Array(len);
    let pos = 0;
    for (let i = 0; i < len; i++) {
      const next = Math.round((i + 1) * ratio);
      let sum = 0, count = 0;
      for (let j = pos; j < next && j < float32.length; j++) {
        sum += float32[j];
        count++;
      }
      pos = next;
      const s = Math.max(-1, Math.min(1, count ? sum / count : 0));
      out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
    }
    return out;
  }

  function waitingText() {
    return role === 'callee'
      ? (ui.waitingForJoin || 'Waiting for them to join…')
      : (ui.waitingForPeer || 'Waiting for them to answer…');
  }

  function pushPcmFrames(int16Chunk) {
    if (!ws || ws.readyState !== WebSocket.OPEN || muted || replaying) return;
    if (peerPresentKnown && !peerPresent) return;
    const merged = new Int16Array(pcmRemainder.length + int16Chunk.length);
    merged.set(pcmRemainder, 0);
    merged.set(int16Chunk, pcmRemainder.length);
    let offset = 0;
    while (offset + FRAME_SAMPLES <= merged.length) {
      ws.send(merged.slice(offset, offset + FRAME_SAMPLES).buffer);
      offset += FRAME_SAMPLES;
    }
    pcmRemainder = merged.slice(offset);
  }

  function syncResumeAudioBtn() {
    const btn = $('resumeAudioBtn');
    if (!btn) return;
    if (!callActive || !playCtx || playCtx.state !== 'suspended') {
      btn.classList.add('hidden');
    } else {
      btn.classList.remove('hidden');
    }
  }

  function checkPlayCtxSuspended() {
    if (!playCtx || playCtx.state !== 'suspended') {
      syncResumeAudioBtn();
      return;
    }
    playCtx.resume().catch(() => {});
    if (!resumeCheckTimer) {
      resumeCheckTimer = setTimeout(() => {
        resumeCheckTimer = null;
        syncResumeAudioBtn();
      }, 600);
    }
  }

  function ensurePlayCtx() {
    if (!AudioCtx) return;
    if (!playCtx) {
      try {
        playCtx = new AudioCtx({ sampleRate: TARGET_RATE });
      } catch (_) {
        playCtx = new AudioCtx();
      }
      if (playCtx && typeof playCtx.addEventListener === 'function') {
        playCtx.addEventListener('statechange', syncResumeAudioBtn);
      }
    }
    if (playCtx.state === 'suspended') checkPlayCtxSuspended();
    else syncResumeAudioBtn();
  }

  function unlockAudioOnGesture() {
    ensurePlayCtx();
    if (!playCtx) return;
    try {
      const silent = playCtx.createBuffer(1, 1, playCtx.sampleRate || TARGET_RATE);
      const node = playCtx.createBufferSource();
      node.buffer = silent;
      node.connect(playCtx.destination);
      node.start(0);
    } catch (_) {}
  }

  async function requestWakeLock() {
    if (!('wakeLock' in navigator) || !navigator.wakeLock || wakeLock) return;
    try {
      wakeLock = await navigator.wakeLock.request('screen');
      if (wakeLock && wakeLock.addEventListener) {
        wakeLock.addEventListener('release', () => { wakeLock = null; });
      }
    } catch (_) {
      wakeLock = null;
    }
  }

  function releaseWakeLock() {
    if (!wakeLock) return;
    const wl = wakeLock;
    wakeLock = null;
    wl.release().catch(() => {});
  }

  function showMicBlockedHelp(err) {
    const card = $('micHelpCard');
    if (card) card.classList.remove('hidden');
    const detail = err && err.name === 'NotAllowedError'
      ? (ui.micPermDenied || 'Microphone permission was blocked.')
      : (ui.micUnavailable || 'Microphone access is unavailable on this browser or link (HTTPS required).');
    showToast(detail);
  }

  function isSpeakerphoneTurnCueActive() {
    if (!callActive || muted || gateMode !== 'aec+gate') return false;
    if (activeSources.length > 0 || inTurnHangover) return true;
    return Boolean(lastServerState && lastServerState.speaker !== role && lastServerState.status === 'playing');
  }

  function refreshTurnStatus() {
    if (!callActive) return;
    if (muted) {
      setStatus(ui.muted || 'Muted', 'muted');
    } else if (lastServerState && lastServerState.status === 'reconnecting') {
      setStatus(ui.reconnecting || 'Reconnecting…', 'speaking');
    } else if (isSpeakerphoneTurnCueActive()) {
      setStatus(ui.waitTurn || "Wait — they're talking", 'speaking');
    } else if (lastServerState && lastServerState.status === 'playing') {
      setStatus(ui.speaking || 'Speaking…', 'speaking');
    } else if (lastServerState && lastServerState.status === 'translating') {
      setStatus(ui.translating || 'Translating…', 'speaking');
    } else if (!peerEverJoined) {
      setStatus(waitingText(), 'idle');
    } else if (peerPresentKnown && !peerPresent) {
      setStatus(ui.peerLeft || 'The other person left the call.', 'idle');
    } else {
      setStatus(ui.listening || 'Listening', 'live');
    }
  }

  function hideCallOnlyControls() {
    if ($('emptyHint')) $('emptyHint').classList.add('hidden');
    if ($('replayBtn')) $('replayBtn').classList.add('hidden');
    const toggles = document.querySelector('.caption-toggles');
    if (toggles) toggles.classList.add('hidden');
    if ($('resumeAudioBtn')) $('resumeAudioBtn').classList.add('hidden');
    if ($('gateToggleRow')) $('gateToggleRow').classList.add('hidden');
    if ($('slowVoiceCloneNote')) $('slowVoiceCloneNote').classList.add('hidden');
  }

  function restoreCallOnlyControls() {
    const hasBubbles = $('captions') && $('captions').querySelector('.bubble');
    if ($('emptyHint') && !hasBubbles) {
      $('emptyHint').textContent = ui.hintJoined || ui.hint;
      $('emptyHint').classList.remove('hidden');
    }
    if ($('replayBtn')) $('replayBtn').classList.remove('hidden');
    const toggles = document.querySelector('.caption-toggles');
    if (toggles) toggles.classList.remove('hidden');
    if ($('gateToggleRow') && role !== 'callee') $('gateToggleRow').classList.remove('hidden');
  }

  function refreshReplayBtn() {
    const rb = $('replayBtn');
    if (!rb) return;
    rb.disabled = lastLineChunks.length === 0 || activeSources.length > 0 || replaying || !callActive;
  }

  function enqueuePcm16(arrayBuffer) {
    ensurePlayCtx();
    const int16 = new Int16Array(arrayBuffer);
    if (!int16.length) return;
    const float32 = new Float32Array(int16.length);
    for (let i = 0; i < int16.length; i++) float32[i] = int16[i] / 0x8000;
    const buf = playCtx.createBuffer(1, float32.length, TARGET_RATE);
    buf.copyToChannel(float32, 0);
    const node = playCtx.createBufferSource();
    node.buffer = buf;
    node.connect(playCtx.destination);
    const startAt = Math.max(playCtx.currentTime + 0.02, nextPlayTime);
    node.start(startAt);
    nextPlayTime = startAt + buf.duration;
    activeSources.push(node);
    if (turnCueTimer) { clearTimeout(turnCueTimer); turnCueTimer = null; }
    inTurnHangover = false;
    refreshReplayBtn();
    refreshTurnStatus();
    node.onended = () => {
      activeSources = activeSources.filter((s) => s !== node);
      if (activeSources.length === 0 && gateMode === 'aec+gate' && callActive) {
        if (turnCueTimer) clearTimeout(turnCueTimer);
        inTurnHangover = true;
        refreshTurnStatus();
        turnCueTimer = setTimeout(() => {
          turnCueTimer = null;
          inTurnHangover = false;
          refreshTurnStatus();
        }, 250);
      } else {
        refreshTurnStatus();
      }
      if (replaying && activeSources.length === 0) {
        if (replayResumeTimer) clearTimeout(replayResumeTimer);
        replayResumeTimer = setTimeout(() => {
          replayResumeTimer = null;
          replaying = false;
          refreshReplayBtn();
        }, 250);
      } else {
        refreshReplayBtn();
      }
    };
  }

  function cancelAudio() {
    if (replayResumeTimer) { clearTimeout(replayResumeTimer); replayResumeTimer = null; }
    if (turnCueTimer) { clearTimeout(turnCueTimer); turnCueTimer = null; }
    inTurnHangover = false;
    replaying = false;
    for (const node of activeSources) { try { node.stop(); } catch (_) {} }
    activeSources = [];
    if (playCtx) nextPlayTime = playCtx.currentTime;
    refreshReplayBtn();
    refreshTurnStatus();
  }

  function replayLastLine() {
    if (lastLineChunks.length === 0 || activeSources.length > 0 || replaying || !callActive) return;
    if (replayResumeTimer) { clearTimeout(replayResumeTimer); replayResumeTimer = null; }
    replaying = true;
    refreshReplayBtn();
    for (const chunk of lastLineChunks) {
      enqueuePcm16(chunk);
    }
    if (activeSources.length === 0) {
      replaying = false;
      refreshReplayBtn();
    }
  }

  function isCaptionsAtBottom(box) {
    return (box.scrollHeight - box.scrollTop - box.clientHeight) <= 40;
  }

  function appendCaption({ primary, secondary, isPeer, captionId }) {
    const box = $('captions');
    const wasAtBottom = isCaptionsAtBottom(box);
    const hint = box.querySelector('.empty-hint');
    if (hint) hint.remove();
    const card = document.createElement('div');
    card.className = `bubble ${isPeer ? 'peer' : 'self'}`;
    if (captionId) card.dataset.captionId = captionId;
    if (isPeer) {
      for (const prev of box.querySelectorAll('.bubble.peer.bubble-latest')) {
        prev.classList.remove('bubble-latest');
      }
      card.classList.add('bubble-latest');
      setTimeout(() => card.classList.remove('bubble-latest'), 2000);
    }
    const p1 = document.createElement('p');
    p1.className = 'bubble-primary';
    p1.textContent = primary;
    card.appendChild(p1);
    if (secondary && secondary.trim() && secondary.trim() !== primary.trim()) {
      const p2 = document.createElement('p');
      p2.className = 'bubble-sub';
      p2.textContent = secondary;
      card.appendChild(p2);
    }
    box.appendChild(card);
    if (wasAtBottom) box.scrollTop = box.scrollHeight;
  }

  function attachRomanCaption(captionId, romanText) {
    if (!captionId || !romanText) return;
    const box = $('captions');
    if (!box) return;
    const bubbles = box.querySelectorAll('.bubble');
    let target = null;
    for (const b of bubbles) {
      if (b.dataset.captionId === captionId) target = b;
    }
    if (!target || target.querySelector('.bubble-roman')) return;
    const wasAtBottom = isCaptionsAtBottom(box);
    const pr = document.createElement('p');
    pr.className = 'bubble-roman';
    pr.textContent = romanText;
    target.appendChild(pr);
    if (wasAtBottom) box.scrollTop = box.scrollHeight;
  }

  const ROMAN_KEY = 'ct_roman_captions';
  let romanEnabled = false;
  try { romanEnabled = localStorage.getItem(ROMAN_KEY) === '1'; } catch (_) {}
  function applyRomanToggle() {
    const box = $('captions');
    if (box) box.dataset.roman = romanEnabled ? '1' : '0';
    const btn = $('romanToggle');
    if (btn) btn.setAttribute('aria-pressed', romanEnabled ? 'true' : 'false');
  }
  applyRomanToggle();
  if ($('romanToggle')) {
    $('romanToggle').addEventListener('click', () => {
      romanEnabled = !romanEnabled;
      try { localStorage.setItem(ROMAN_KEY, romanEnabled ? '1' : '0'); } catch (_) {}
      applyRomanToggle();
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'roman_captions', enabled: romanEnabled }));
      }
    });
  }

  const SLOW_KEY = 'ct_slow_voice';
  function updateAiVoiceBadge() {
    const badge = $('aiVoiceBadge');
    if (!badge) return;
    const cloned = peerOwnVoiceActive && !slowVoiceEnabled;
    const label = cloned
      ? (ui.aiVoiceCloned || 'AI copy of their voice')
      : (ui.aiVoice || 'AI voice');
    badge.textContent = label;
    badge.setAttribute('aria-label', label);
  }
  try { slowVoiceEnabled = localStorage.getItem(SLOW_KEY) === '1'; } catch (_) {}
  function applySlowVoiceToggle() {
    document.body.classList.toggle('slow-voice', slowVoiceEnabled);
    const btn = $('slowVoiceToggle');
    if (btn) btn.setAttribute('aria-pressed', slowVoiceEnabled ? 'true' : 'false');
    const note = $('slowVoiceCloneNote');
    if (note) note.classList.toggle('hidden', !(slowVoiceEnabled && peerOwnVoiceActive));
    updateAiVoiceBadge();
  }
  applySlowVoiceToggle();
  if ($('slowVoiceToggle')) {
    $('slowVoiceToggle').addEventListener('click', () => {
      slowVoiceEnabled = !slowVoiceEnabled;
      try { localStorage.setItem(SLOW_KEY, slowVoiceEnabled ? '1' : '0'); } catch (_) {}
      applySlowVoiceToggle();
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'slow_voice', enabled: slowVoiceEnabled }));
      }
    });
  }

  function updateHud(hud) {
    if (!hud) return;
    if (hud.last) {
      const ms = hud.last.eos_to_first_audio_ms;
      const limit = hud.last.direction === 'direct' ? targets.direct : targets.translate;
      const cls = ms <= limit ? 'good' : (ms <= limit * 1.4 ? 'warn' : 'bad');

      const chip = $('latencyChip');
      chip.textContent = `⚡ ${ms} ms`;
      chip.className = `latency-chip ${cls}`;

      const el = $('hudLast');
      el.textContent = `${ms} ms${hud.last.speculative_hit ? ' ⚡' : ''}`;
      el.className = cls;

      const ttfa = $('hudTtfa');
      ttfa.textContent = `${hud.last.tts_ttfa_ms} ms`;
      ttfa.className = hud.last.tts_ttfa_ms <= targets.tts_ttfa ? 'good' : 'warn';
    }
    const fmt = (b) => (b && b.count ? `${b.p50_ms}/${b.p95_ms} ms` : '—');
    $('hudDirect').textContent = fmt(hud.direct);
    $('hudTr').textContent = fmt(hud.translate);
  }

  function renderOwnVoiceNote(msg) {
    const mine = msg.role === role;
    const learning = msg.status === 'learning' || msg.status === 'learnt';
    if (learning && !mine) return; // the peer's note already says they agreed
    if (mine) myOwnVoiceMsg = msg;
    else peerOwnVoiceMsg = msg;
    const isUnavailable = msg.status === 'off' && msg.reason === 'unavailable';
    const text = {
      consented: mine
        ? (ui.ownVoiceMineConsented || 'Your voice will be used once you have talked for a few seconds.')
        : (ui.ownVoicePeerConsented || 'They agreed to use their own voice.'),
      on: mine
        ? (ui.ownVoiceMineOn || 'The other person now hears your translation in your own (AI-cloned) voice.')
        : (ui.ownVoicePeerOn || 'You now hear their translation in their own (AI-cloned) voice.'),
      off: isUnavailable
        ? (mine
          ? (ui.ownVoiceMineUnavailable || 'Own voice not available right now, using a standard voice.')
          : (ui.ownVoicePeerUnavailable || 'Their own voice is not available, using a standard voice.'))
        : (mine
          ? (ui.ownVoiceMineOff || 'Your voice is not cloned. A standard voice is used.')
          : (ui.ownVoicePeerOff || 'They chose a standard voice.')),
    };
    if (mine) {
      const note = $('ownVoiceNote');
      if (!note) return;
      $('ownVoiceText').textContent = learning
        ? `${text.consented} (${msg.have} / ${msg.need} s)`
        : (text[msg.status] || text.off);
      $('ownVoiceOff').classList.toggle('hidden', msg.status === 'off');
      note.classList.remove('hidden');
    } else {
      const peerNote = $('peerOwnVoiceNote');
      const peerText = $('peerOwnVoiceText');
      if (peerText) peerText.textContent = text[msg.status] || text.off;
      if (peerNote) peerNote.classList.remove('hidden');
      peerOwnVoiceActive = msg.status === 'consented' || msg.status === 'on';
      applySlowVoiceToggle();
    }
  }

  function openSocket() {
    if (connectTimer) { clearTimeout(connectTimer); connectTimer = null; }
    if (ws && (ws.readyState === WebSocket.CONNECTING || ws.readyState === WebSocket.OPEN)) {
      const prev = ws;
      prev.onopen = null;
      prev.onmessage = null;
      prev.onclose = null;
      prev.close();
    }
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${proto}://${location.host}/ws/call/${encodeURIComponent(roomId)}/${encodeURIComponent(role)}`);
    ws.binaryType = 'arraybuffer';
    connectTimer = setTimeout(() => {
      if (ws && ws.readyState === WebSocket.CONNECTING) ws.close();
    }, 6000);
    const sendOwnVoice = (enabled) => {
      ownVoiceAnswered = true;
      if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'own_voice', enabled }));
      $('ownVoiceAsk').classList.add('hidden');
    };
    const ownOff = $('ownVoiceOff');
    if (ownOff && !ownOff.dataset.bound) {
      ownOff.dataset.bound = '1';
      ownOff.addEventListener('click', () => sendOwnVoice(false));
      $('ownVoiceYes').addEventListener('click', () => sendOwnVoice(true));
      $('ownVoiceNo').addEventListener('click', () => sendOwnVoice(false));
    }

    ws.onmessage = (ev) => {
      if (ev.data instanceof ArrayBuffer) {
        if (!replaying) {
          currentLineChunks.push(ev.data.slice(0));
          lastLineChunks = currentLineChunks;
        }
        enqueuePcm16(ev.data);
        return;
      }
      const msg = JSON.parse(ev.data);
      if (msg.type === 'ready') {
        reconnectAttempts = 0;
        targets = msg.targets_ms || targets;
        if (role === 'callee') applyLocale(msg.src_lang);
        peerOwnVoiceActive = !!msg.peer_own_voice;
        updateAiVoiceBadge();
        if (role === 'caller') {
          roomLangs = {
            lang_a: msg.src_lang,
            lang_b: msg.tgt_lang,
            clone_voice: !!msg.own_voice_offered,
            gate_mode: msg.gate_mode || 'aec+gate',
          };
        }
        const tgtKey = 'lang_' + String(msg.tgt_lang || '').split('-')[0].toLowerCase();
        $('peerLang').dataset.resolved = '1';
        $('peerLang').textContent = (role === 'callee' && ui[tgtKey]) || msg.tgt_label || msg.tgt_lang;
        gateMode = msg.gate_mode || 'aec+gate';
        $('gateToggle').checked = gateMode === 'aec+gate';
        $('joinBtn').classList.add('hidden');
        $('activeControls').classList.remove('hidden');
        if (muted) {
          setStatus(ui.muted || 'Muted', 'muted');
        } else if (!peerEverJoined) {
          setStatus(waitingText(), 'idle');
          if (role === 'caller') scheduleNoAnswerNudge();
        } else {
          setStatus(ui.listening || 'Listening', 'live');
        }
        if (!timerId) startTimer();
        // Ask this person (on their own screen) before their voice is ever cloned.
        $('ownVoiceAsk').classList.toggle('hidden', !(msg.own_voice_offered && !msg.own_voice_consent && !ownVoiceAnswered));
      } else if (msg.type === 'own_voice') {
        renderOwnVoiceNote(msg);
      } else if (msg.type === 'hearing') {
        const bar = $('hearingBar');
        bar.textContent = `${ui.hearingPrefix || 'Listening… '}${msg.text}`;
        bar.classList.remove('hidden');
      } else if (msg.type === 'caption') {
        $('hearingBar').classList.add('hidden');
        appendCaption({
          primary: msg.tgt_text,
          secondary: msg.src_text,
          isPeer: true,
          captionId: msg.caption_id,
        });
      } else if (msg.type === 'caption_echo') {
        $('hearingBar').classList.add('hidden');
        const hasSrc = msg.src_text && msg.src_text.trim();
        appendCaption({
          primary: hasSrc ? msg.src_text : msg.tgt_text,
          secondary: hasSrc ? msg.tgt_text : '',
          isPeer: false,
          captionId: msg.caption_id,
        });
      } else if (msg.type === 'caption_roman') {
        attachRomanCaption(msg.caption_id, msg.roman);
      } else if (msg.type === 'cancel_audio') {
        cancelAudio();
    currentLineChunks = [];
    lastLineChunks = [];
    refreshReplayBtn();
      } else if (msg.type === 'latency') {
        updateHud(msg.hud);
      } else if (msg.type === 'gate_mode') {
        // Room-wide mode change (the caller flipped the headphones switch): both screens follow it.
        gateMode = msg.mode === 'aec_only' ? 'aec_only' : 'aec+gate';
        if ($('gateToggle')) $('gateToggle').checked = gateMode === 'aec+gate';
        refreshTurnStatus();
      } else if (msg.type === 'state') {
        if (msg.speaker && msg.speaker !== role) {
          peerEverJoined = true;
          peerPresentKnown = true;
          peerPresent = true;
        }
        if (msg.status === 'translating') currentLineChunks = [];
        lastServerState = { speaker: msg.speaker, status: msg.status };
        refreshTurnStatus();
      } else if (msg.type === 'participants') {
        const peerRole = role === 'caller' ? 'callee' : 'caller';
        const roles = Array.isArray(msg.roles) ? msg.roles : [];
        const peerHere = roles.includes(peerRole);
        peerPresentKnown = true;
        peerPresent = peerHere;
        const banner = $('peerLeftBanner');
        if (peerHere) {
          const justJoined = !peerEverJoined;
          peerEverJoined = true;
          hideNoAnswerNudge();
          if (banner) banner.classList.add('hidden');
          if (justJoined && callActive && !muted) {
            setStatus(ui.listening || 'Listening', 'live');
          }
        } else if (peerEverJoined && callActive && !intentionalClose) {
          if (banner) banner.classList.remove('hidden');
          lastServerState = null;
          refreshTurnStatus();
        } else if (!peerEverJoined && callActive && !intentionalClose && !muted) {
          setStatus(waitingText(), 'idle');
        }
      } else if (msg.type === 'declined') {
        if (role === 'caller') {
          hideNoAnswerNudge();
          const dc = $('peerDeclinedCard');
          if (dc) dc.classList.remove('hidden');
          endCall();
          if ($('memoryBtn')) $('memoryBtn').classList.add('hidden');
          setStatus(ui.callDeclined || 'Call declined', 'idle');
        }
      } else if (msg.type === 'gate') {
        $('gateMeta').textContent = `fwd ${msg.forwarded_frames} · drop ${msg.dropped_frames}`;
      } else if (msg.type === 'limit_reached') {
        intentionalClose = true;
        showToast(ui.limitReached || 'Call time limit reached.');
        endCall();
      } else if (msg.type === 'error') {
        if (msg.message) console.error('call server error:', msg.message);
        // The caller (family member, English UI) keeps the server's specific reason; the elder gets a plain localized line.
        showToast(role === 'caller' && msg.message ? msg.message : (ui.callError || 'Something went wrong. Please try again.'));
      }
    };

    ws.onopen = () => {
      if (connectTimer) { clearTimeout(connectTimer); connectTimer = null; }
      if (romanEnabled && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'roman_captions', enabled: true }));
      }
      if (slowVoiceEnabled && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'slow_voice', enabled: true }));
      }
      if (muted && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'mute', value: true }));
      }
      if (pingId) clearInterval(pingId);
      pingId = setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: 'ping' }));
        }
      }, 20000);
      if (!capCtx && stream && AudioCtx) {
        capCtx = new AudioCtx();
        if (capCtx.state === 'suspended') capCtx.resume().catch(() => {});
        source = capCtx.createMediaStreamSource(stream);
        processor = capCtx.createScriptProcessor(2048, 1, 1);
        processor.onaudioprocess = (e) => {
          const pcm = downsampleToInt16(e.inputBuffer.getChannelData(0), capCtx.sampleRate, TARGET_RATE);
          pushPcmFrames(pcm);
        };
        source.connect(processor);
        processor.connect(capCtx.destination);
      }
    };

    ws.onclose = (ev) => {
      if (connectTimer) { clearTimeout(connectTimer); connectTimer = null; }
      if (pingId) { clearInterval(pingId); pingId = null; }
      // 1008 bad role, 4000 another tab took this seat (retrying would kick it off), 4404 no such room.
      const terminalCode = ev && (ev.code === 1008 || ev.code === 4000 || ev.code === 4404);
      if (!intentionalClose && stream && reconnectAttempts < 5 && !terminalCode) {
        reconnectAttempts += 1;
        const delayMs = Math.min(8000, 500 * (2 ** (reconnectAttempts - 1)));
        setStatus(ui.reconnecting || 'Reconnecting…', 'speaking');
        if (reconnectTimer) clearTimeout(reconnectTimer);
        reconnectTimer = setTimeout(openSocket, delayMs);
        return;
      }
      reconnectAttempts = 5;
      hideNoAnswerNudge();
      stopTimer();
      $('activeControls').classList.add('hidden');
      if (terminalCode) hideCallOnlyControls();
      if (!intentionalClose && stream) {
        const code = ev && ev.code;
        if (code === 4000) {
          const msg = ui.movedToAnotherScreen || 'This call is open on another screen.';
          setStatus(msg, 'idle');
          showToast(msg);
          $('joinBtn').disabled = true;
          $('joinBtn').classList.add('hidden');
        } else if (code === 4404) {
          const msg = ui.callLinkEnded || 'This call link has ended.';
          setStatus(msg, 'idle');
          showToast(msg);
          $('joinBtn').disabled = true;
          $('joinBtn').classList.add('hidden');
        } else {
          setStatus(ui.connectionLost || 'Connection lost', 'idle');
          showToast(ui.connectionLostToast || 'Connection lost. Tap Start speaking to rejoin.');
          if ($('emptyHint')) $('emptyHint').textContent = ui.hint;
          $('joinBtn').disabled = false;
          $('joinBtn').classList.remove('hidden');
        }
      } else {
        setStatus(ui.ended || 'Call ended', 'idle');
      }
    };
  }

  async function startCall() {
    stopRingtone();
    intentionalClose = false;
    reconnectAttempts = 0;
    lastServerState = null;
    peerPresentKnown = false;
    peerPresent = false;
    $('joinBtn').disabled = true;
    if ($('micHelpCard')) $('micHelpCard').classList.add('hidden');
    if ($('peerDeclinedCard')) $('peerDeclinedCard').classList.add('hidden');
    if ($('toast')) $('toast').classList.add('hidden');
    restoreCallOnlyControls();
    unlockAudioOnGesture();
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showMicBlockedHelp({ name: 'NotSupportedError' });
      $('joinBtn').disabled = false;
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
    } catch (err) {
      showMicBlockedHelp(err);
      $('joinBtn').disabled = false;
      return;
    }
    callActive = true;
    refreshTurnStatus();
    requestWakeLock();
    openSocket();
  }

  function answerIncomingCall() {
    stopRingtone();
    unlockAudioOnGesture();
    setIncomingVisible(false);
    playCachedGreetingOnce();
    startCall();
  }

  function declineIncomingCall() {
    stopRingtone();
    intentionalClose = true;
    callActive = false;
    releaseWakeLock();
    cancelAudio();
    currentLineChunks = [];
    lastLineChunks = [];
    refreshReplayBtn();
    if (roomId) {
      fetch(`/api/rooms/${encodeURIComponent(roomId)}/decline`, { method: 'POST' }).catch(() => {});
    }
    setDeclinedVisible(true);
  }

  function hideNoAnswerNudge() {
    if (noAnswerTimer) { clearTimeout(noAnswerTimer); noAnswerTimer = null; }
    if ($('noAnswerNudge')) $('noAnswerNudge').classList.add('hidden');
  }

  function scheduleNoAnswerNudge() {
    if (noAnswerTimer) { clearTimeout(noAnswerTimer); noAnswerTimer = null; }
    if (role !== 'caller' || peerEverJoined || !callActive || intentionalClose) return;
    const delayMs = (typeof window.__CT_NO_ANSWER_MS === 'number' && window.__CT_NO_ANSWER_MS > 0)
      ? window.__CT_NO_ANSWER_MS
      : 45000;
    noAnswerTimer = setTimeout(() => {
      if (role === 'caller' && !peerEverJoined && callActive && !intentionalClose && $('noAnswerNudge')) {
        $('noAnswerNudge').classList.remove('hidden');
      }
    }, delayMs);
  }

  async function currentCalleeUrl() {
    // Ask the server: its link carries the access key (the page URL has the key stripped).
    let path = `/call/${encodeURIComponent(roomId)}?role=callee`;
    try {
      const r = await fetch(`/api/rooms/${encodeURIComponent(roomId)}`);
      if (r.ok) {
        const info = await r.json();
        if (info && typeof info.callee_url === 'string' && info.callee_url.startsWith('/call/')) path = info.callee_url;
      }
    } catch (_) {}
    const u = new URL(path, location.origin);
    if (roomLangs && roomLangs.lang_b && !u.searchParams.has('lang')) u.searchParams.set('lang', roomLangs.lang_b);
    return u.toString();
  }

  async function shareCalleeUrl(url, triggerBtn, copyOnly = false) {
    if (navigator.share && !copyOnly) {
      try {
        await navigator.share({ title: ui.translatedCall || 'Join my translated call', url });
        return;
      } catch (_) {}
    }
    try {
      await navigator.clipboard.writeText(url);
    } catch (_) {}
    if (triggerBtn) {
      const prev = triggerBtn.textContent;
      triggerBtn.textContent = ui.atCopied || 'Copied!';
      setTimeout(() => { triggerBtn.textContent = prev; }, 1400);
    }
  }

  async function callAgain() {
    const btn = $('callAgainBtn');
    if (btn) btn.disabled = true;
    try {
      let payload = roomLangs || { lang_a: 'en-IN', lang_b: 'kn-IN' };
      // Prefer the room's own settings: keeps an auto-detect ('unknown') callee language, which
      // the ready message reports as the resolved fallback.
      try {
        const info = await fetch(`/api/rooms/${encodeURIComponent(roomId)}`);
        if (info.ok) {
          const r = await info.json();
          if (r && r.lang_a && r.lang_b) {
            payload = { lang_a: r.lang_a, lang_b: r.lang_b, clone_voice: !!r.clone_voice, gate_mode: r.gate_mode || payload.gate_mode };
          }
        }
      } catch (_) {}
      const resp = await fetch('/api/rooms', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (resp.ok) {
        const data = await resp.json();
        if (data && data.caller_url && data.callee_url) {
          const callerPath = rawPeerParam
            ? `${data.caller_url}&peer=${encodeURIComponent(rawPeerParam)}`
            : data.caller_url;
          const fullCallee = `${location.origin}${data.callee_url}`;
          if ($('callAgainUrlText')) $('callAgainUrlText').textContent = fullCallee;
          if ($('callAgainJoinBtn')) $('callAgainJoinBtn').href = callerPath;
          const copyBtn = $('callAgainCopyBtn');
          if (copyBtn) {
            copyBtn.onclick = () => shareCalleeUrl(fullCallee, copyBtn, true);
          }
          const shareBtn = $('callAgainShareBtn');
          if (shareBtn && navigator.share) {
            shareBtn.classList.remove('hidden');
            shareBtn.onclick = () => shareCalleeUrl(fullCallee, shareBtn);
          }
          if (btn) btn.classList.add('hidden');
          if ($('callAgainShare')) $('callAgainShare').classList.remove('hidden');
          return;
        }
      }
    } catch (_) {}
    if (btn) btn.disabled = false;
    showToast(ui.callError || 'Something went wrong. Please try again.');
  }

  function endCall() {
    stopRingtone();
    intentionalClose = true;
    callActive = false;
    releaseWakeLock();
    if (connectTimer) { clearTimeout(connectTimer); connectTimer = null; }
    if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
    if (resumeCheckTimer) { clearTimeout(resumeCheckTimer); resumeCheckTimer = null; }
    hideNoAnswerNudge();
    if ($('resumeAudioBtn')) $('resumeAudioBtn').classList.add('hidden');
    if (pingId) { clearInterval(pingId); pingId = null; }
    stopTimer();
    cancelAudio();
    currentLineChunks = [];
    lastLineChunks = [];
    refreshReplayBtn();
    if (ws && ws.readyState === WebSocket.OPEN) {
      const closingWs = ws;
      ws = null;
      closingWs.send(JSON.stringify({ type: 'hangup' }));
      setTimeout(() => closingWs.close(), 150);
    } else if (ws && ws.readyState === WebSocket.CONNECTING) {
      ws.onopen = null;
      ws.onmessage = null;
      ws.onclose = null;
      ws.close();
      ws = null;
    }
    if (processor) { processor.disconnect(); processor = null; }
    if (source) { source.disconnect(); source = null; }
    if (capCtx) { capCtx.close().catch(() => {}); capCtx = null; }
    if (stream) { stream.getTracks().forEach((t) => t.stop()); stream = null; }
    setStatus(ui.ended || 'Call ended', 'idle');
    $('activeControls').classList.add('hidden');
    hideCallOnlyControls();
    if ($('peerLeftBanner')) $('peerLeftBanner').classList.add('hidden');
    if ($('ownVoiceAsk')) $('ownVoiceAsk').classList.add('hidden');
    if ($('ownVoiceNote')) $('ownVoiceNote').classList.add('hidden');
    if ($('peerOwnVoiceNote')) $('peerOwnVoiceNote').classList.add('hidden');
    if ($('afterCallHomeBtn')) $('afterCallHomeBtn').classList.remove('hidden');
    const mb = $('memoryBtn');
    if (mb && !/(?:^|; )ct_guest=1/.test(document.cookie)) { // guests from /test have no saved memories
      mb.classList.remove('hidden');
      mb.onclick = async (e) => {
        e.preventDefault();
        const prevText = mb.textContent;
        mb.textContent = ui.savingMemory || 'Saving memory & voice recap…';
        try {
          const resp = await fetch(`/api/rooms/${encodeURIComponent(roomId)}/memory`, { method: 'POST' });
          if (resp.ok) {
            location.href = role === 'callee'
              ? `/memories?lang=${encodeURIComponent(calleeLangCode || 'en-IN')}`
              : '/memories';
            return;
          }
        } catch (_) {}
        mb.textContent = prevText;
        showToast(ui.saveMemoryFailed || 'Could not save memory. Please try again.');
      };
    }
  }

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState !== 'visible' || !callActive || intentionalClose) return;
    if (playCtx && playCtx.state === 'suspended') checkPlayCtxSuspended();
    if (capCtx && capCtx.state === 'suspended') capCtx.resume().catch(() => {});
    requestWakeLock();
    if ((!ws || ws.readyState === WebSocket.CLOSED) && stream && reconnectAttempts < 5) {
      if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
      reconnectAttempts += 1;
      openSocket();
    }
  });

  window.addEventListener('online', () => {
    if (!callActive || intentionalClose || !stream) return;
    if ((!ws || ws.readyState === WebSocket.CLOSED || ws.readyState === WebSocket.CLOSING) && reconnectAttempts < 5) {
      if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
      reconnectAttempts += 1;
      setStatus(ui.reconnecting || 'Reconnecting…', 'speaking');
      openSocket();
    }
  });

  if ($('answerBtn')) $('answerBtn').onclick = answerIncomingCall;
  if ($('declineBtn')) $('declineBtn').onclick = declineIncomingCall;
  $('joinBtn').onclick = startCall;
  if ($('retryMicBtn')) $('retryMicBtn').onclick = startCall;
  if ($('peerLeftHangupBtn')) $('peerLeftHangupBtn').onclick = endCall;
  if ($('callAgainBtn')) $('callAgainBtn').onclick = callAgain;
  if ($('noAnswerShareBtn')) {
    $('noAnswerShareBtn').onclick = async () => {
      await shareCalleeUrl(await currentCalleeUrl(), $('noAnswerShareBtn'));
      hideNoAnswerNudge();
      scheduleNoAnswerNudge();
    };
  }
  $('hangupBtn').onclick = endCall;
  $('muteBtn').onclick = () => {
    muted = !muted;
    $('muteBtn').textContent = muted ? '🔇' : '🎙';
    $('muteBtn').classList.toggle('muted', muted);
    $('muteBtn').setAttribute('aria-pressed', String(muted));
    $('muteBtn').setAttribute('aria-label', muted ? (ui.unmuteAria || ui.unmute) : (ui.muteAria || ui.mute));
    $('muteLabel').textContent = muted ? (ui.unmute || 'Unmute') : (ui.mute || 'Mute');
    if (muted) {
      setStatus(ui.muted || 'Muted', 'muted');
    } else if (!peerEverJoined) {
      setStatus(waitingText(), 'idle');
    } else {
      setStatus(ui.listening || 'Listening', 'live');
    }
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'mute', value: muted }));
    }
  };
  $('gateToggle').onchange = () => {
    gateMode = $('gateToggle').checked ? 'aec+gate' : 'aec_only';
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'gate_mode', mode: gateMode }));
    }
    refreshTurnStatus();
  };
  if ($('replayBtn')) $('replayBtn').onclick = replayLastLine;
  if ($('resumeAudioBtn')) {
    $('resumeAudioBtn').onclick = () => {
      if (resumeCheckTimer) { clearTimeout(resumeCheckTimer); resumeCheckTimer = null; }
      if (playCtx) {
        Promise.resolve(playCtx.resume()).then(() => syncResumeAudioBtn()).catch(() => {});
      }
      if (capCtx && capCtx.state === 'suspended') {
        Promise.resolve(capCtx.resume()).catch(() => {});
      }
      syncResumeAudioBtn();
    };
  }
  $('devStatsToggle').onclick = () => {
    const open = $('devDrawer').classList.toggle('hidden') === false;
    $('devStatsToggle').classList.toggle('active', open);
    $('devStatsToggle').setAttribute('aria-expanded', String(open));
  };
})();
