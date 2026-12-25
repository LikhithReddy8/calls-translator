(() => {
  const TARGET_RATE = 16000;
  const FRAME_SAMPLES = 320; // 20 ms at 16 kHz
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const params = new URLSearchParams(location.search);
  const parts = location.pathname.split('/').filter(Boolean);
  const roomId = parts[1] || '';
  const role = params.get('role') || 'caller';
  const defaultPeer = role === 'caller' ? 'Guest' : 'Caller';
  const peerDisplayName = (params.get('peer') || defaultPeer).trim() || defaultPeer;

  const $ = (id) => document.getElementById(id);
  let ws = null;
  let stream = null;
  let capCtx = null;
  let processor = null;
  let source = null;
  let playCtx = null;
  let wakeLock = null;
  let callActive = false;
  let nextPlayTime = 0;
  let activeSources = [];
  let muted = false;
  let pcmRemainder = new Int16Array(0);
  let timerId = null;
  let pingId = null;
  let callStartedAt = 0;
  let intentionalClose = false;
  let reconnectAttempts = 0;
  let reconnectTimer = null;
  let targets = { direct: 500, translate: 800, tts_ttfa: 120 };
  let ui = (window.CT_I18N && window.CT_I18N['en-IN']) || {};

  function applyLocale(langCode) {
    const dict = (window.CT_I18N && window.CT_I18N[langCode]) || (window.CT_I18N && window.CT_I18N['en-IN']);
    if (!dict) return;
    ui = dict;
    const homeLink = document.querySelector('.call-header a.chip-link');
    if (homeLink) homeLink.textContent = ui.home;
    const joinBtn = $('joinBtn');
    if (joinBtn) joinBtn.textContent = ui.start;
    const muteLbl = $('muteLabel');
    if (muteLbl) muteLbl.textContent = muted ? ui.unmute : ui.mute;
    const endLbl = document.querySelector('#hangupBtn + span');
    if (endLbl) endLbl.textContent = ui.end;
    const mb = $('memoryBtn');
    if (mb) mb.textContent = ui.saveMemory;
    const hint = document.querySelector('.empty-hint');
    if (hint) hint.textContent = ui.hint;
  }

  if (role === 'callee') {
    document.body.classList.add('callee-a11y');
  }
  if (isIOS && $('iosSilentHint')) {
    $('iosSilentHint').classList.remove('hidden');
  }

  $('peerName').textContent = peerDisplayName;
  $('avatarRing').textContent = peerDisplayName[0].toUpperCase();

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

  function pushPcmFrames(int16Chunk) {
    if (!ws || ws.readyState !== WebSocket.OPEN || muted) return;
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

  function ensurePlayCtx() {
    if (!AudioCtx) return;
    if (!playCtx) {
      try {
        playCtx = new AudioCtx({ sampleRate: TARGET_RATE });
      } catch (_) {
        // Older iOS Safari versions ignore/reject forced sample rates; Web Audio resamples buffers cleanly.
        playCtx = new AudioCtx();
      }
    }
    if (playCtx.state === 'suspended') playCtx.resume().catch(() => {});
  }

  function unlockAudioOnGesture() {
    // Must execute synchronously inside a user tap handler so iOS Safari unlocks playback.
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
      ? 'Microphone permission was blocked.'
      : 'Microphone access is unavailable on this browser or link (HTTPS required).';
    showToast(detail);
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
    node.onended = () => {
      activeSources = activeSources.filter((s) => s !== node);
    };
  }

  function cancelAudio() {
    for (const node of activeSources) { try { node.stop(); } catch (_) {} }
    activeSources = [];
    if (playCtx) nextPlayTime = playCtx.currentTime;
  }

  function appendCaption({ primary, secondary, isPeer }) {
    const box = $('captions');
    const hint = box.querySelector('.empty-hint');
    if (hint) hint.remove();
    const card = document.createElement('div');
    card.className = `bubble ${isPeer ? 'peer' : 'self'}`;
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
    box.scrollTop = box.scrollHeight;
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

  function openSocket() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${proto}://${location.host}/ws/call/${encodeURIComponent(roomId)}/${encodeURIComponent(role)}`);
    ws.binaryType = 'arraybuffer';

    ws.onmessage = (ev) => {
      if (ev.data instanceof ArrayBuffer) {
        enqueuePcm16(ev.data);
        return;
      }
      const msg = JSON.parse(ev.data);
      if (msg.type === 'ready') {
        reconnectAttempts = 0;
        targets = msg.targets_ms || targets;
        if (role === 'callee') applyLocale(msg.src_lang);
        $('peerLang').textContent = msg.tgt_label || msg.tgt_lang;
        $('gateToggle').checked = msg.gate_mode === 'aec+gate';
        $('joinBtn').classList.add('hidden');
        $('activeControls').classList.remove('hidden');
        setStatus(ui.listening || 'Listening', 'live');
        if (!timerId) startTimer();
      } else if (msg.type === 'hearing') {
        const bar = $('hearingBar');
        bar.textContent = `Listening… ${msg.text}`;
        bar.classList.remove('hidden');
      } else if (msg.type === 'caption') {
        $('hearingBar').classList.add('hidden');
        appendCaption({
          primary: msg.tgt_text,
          secondary: msg.src_text,
          isPeer: true,
        });
      } else if (msg.type === 'caption_echo') {
        $('hearingBar').classList.add('hidden');
        const hasSrc = msg.src_text && msg.src_text.trim();
        appendCaption({
          primary: hasSrc ? msg.src_text : msg.tgt_text,
          secondary: hasSrc ? msg.tgt_text : '',
          isPeer: false,
        });
      } else if (msg.type === 'cancel_audio') {
        cancelAudio();
      } else if (msg.type === 'latency') {
        updateHud(msg.hud);
      } else if (msg.type === 'state') {
        if (muted) setStatus(ui.muted || 'Muted', 'muted');
        else if (msg.status === 'reconnecting') setStatus(ui.reconnecting || 'Reconnecting…', 'speaking');
        else if (msg.status === 'playing') setStatus(ui.speaking || 'Speaking…', 'speaking');
        else if (msg.status === 'translating') setStatus(ui.translating || 'Translating…', 'speaking');
        else setStatus(ui.listening || 'Listening', 'live');
      } else if (msg.type === 'gate') {
        $('gateMeta').textContent = `fwd ${msg.forwarded_frames} · drop ${msg.dropped_frames}`;
      } else if (msg.type === 'limit_reached') {
        intentionalClose = true;
        showToast(msg.message);
        endCall();
      } else if (msg.type === 'error') {
        showToast(msg.message || 'Call error.');
      }
    };

    ws.onopen = () => {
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

    ws.onclose = () => {
      if (pingId) { clearInterval(pingId); pingId = null; }
      if (!intentionalClose && stream && reconnectAttempts < 5) {
        reconnectAttempts += 1;
        const delayMs = Math.min(8000, 500 * (2 ** (reconnectAttempts - 1)));
        setStatus('Reconnecting…', 'speaking');
        reconnectTimer = setTimeout(openSocket, delayMs);
        return;
      }
      stopTimer();
      setStatus('Call ended', 'idle');
      $('activeControls').classList.add('hidden');
    };
  }

  async function startCall() {
    intentionalClose = false;
    reconnectAttempts = 0;
    $('joinBtn').disabled = true;
    if ($('micHelpCard')) $('micHelpCard').classList.add('hidden');
    if ($('toast')) $('toast').classList.add('hidden');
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
    requestWakeLock();
    openSocket();
  }

  function endCall() {
    intentionalClose = true;
    callActive = false;
    releaseWakeLock();
    if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
    if (pingId) { clearInterval(pingId); pingId = null; }
    stopTimer();
    cancelAudio();
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'hangup' }));
      setTimeout(() => ws && ws.close(), 150);
    }
    if (processor) { processor.disconnect(); processor = null; }
    if (source) { source.disconnect(); source = null; }
    if (capCtx) { capCtx.close().catch(() => {}); capCtx = null; }
    if (stream) { stream.getTracks().forEach((t) => t.stop()); stream = null; }
    setStatus('Call ended', 'idle');
    $('activeControls').classList.add('hidden');
    const mb = $('memoryBtn');
    if (mb) {
      mb.classList.remove('hidden');
      mb.onclick = async (e) => {
        e.preventDefault();
        mb.textContent = 'Saving memory & voice recap…';
        await fetch(`/api/rooms/${encodeURIComponent(roomId)}/memory`, { method: 'POST' });
        location.href = '/memories';
      };
    }
  }

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState !== 'visible' || !callActive || intentionalClose) return;
    if (playCtx && playCtx.state === 'suspended') playCtx.resume().catch(() => {});
    if (capCtx && capCtx.state === 'suspended') capCtx.resume().catch(() => {});
    requestWakeLock();
    if ((!ws || ws.readyState === WebSocket.CLOSED) && stream && reconnectAttempts < 5) {
      reconnectAttempts += 1;
      openSocket();
    }
  });

  $('joinBtn').onclick = startCall;
  if ($('retryMicBtn')) $('retryMicBtn').onclick = startCall;
  $('hangupBtn').onclick = endCall;
  $('muteBtn').onclick = () => {
    muted = !muted;
    $('muteBtn').textContent = muted ? '🔇' : '🎙';
    $('muteBtn').classList.toggle('muted', muted);
    $('muteLabel').textContent = muted ? (ui.unmute || 'Unmute') : (ui.mute || 'Mute');
    setStatus(muted ? (ui.muted || 'Muted') : (ui.listening || 'Listening'), muted ? 'muted' : 'live');
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'mute', value: muted }));
    }
  };
  $('gateToggle').onchange = () => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'gate_mode', mode: $('gateToggle').checked ? 'aec+gate' : 'aec_only' }));
    }
  };
  $('devStatsToggle').onclick = () => {
    const open = $('devDrawer').classList.toggle('hidden') === false;
    $('devStatsToggle').classList.toggle('active', open);
    $('devStatsToggle').setAttribute('aria-expanded', String(open));
  };
})();
