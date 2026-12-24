(() => {
  const TARGET_RATE = 16000;
  const FRAME_SAMPLES = 320; // 20 ms at 16 kHz
  const parts = location.pathname.split('/').filter(Boolean);
  const roomId = parts[1] || '';
  const role = new URLSearchParams(location.search).get('role') || 'caller';

  const $ = (id) => document.getElementById(id);
  let ws = null;
  let stream = null;
  let capCtx = null;
  let processor = null;
  let source = null;
  let playCtx = null;
  let nextPlayTime = 0;
  let activeSources = [];
  let muted = false;
  let pcmRemainder = new Int16Array(0);
  let targets = { direct: 500, translate: 800, tts_ttfa: 120 };

  $('roleBadge').textContent = `${role.toUpperCase()} · Room ${roomId}`;

  function showToast(msg) {
    const el = $('toast');
    el.textContent = msg;
    el.classList.remove('hidden');
  }

  function setState(text, cls) {
    const el = $('statePill');
    el.textContent = text;
    el.className = `state ${cls}`;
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
      const frame = merged.slice(offset, offset + FRAME_SAMPLES);
      ws.send(frame.buffer);
      offset += FRAME_SAMPLES;
    }
    pcmRemainder = merged.slice(offset);
  }

  function ensurePlayCtx() {
    if (!playCtx) {
      playCtx = new AudioContext({ sampleRate: TARGET_RATE });
    }
    if (playCtx.state === 'suspended') {
      playCtx.resume().catch(() => {});
    }
  }

  function enqueuePcm16(arrayBuffer) {
    ensurePlayCtx();
    const int16 = new Int16Array(arrayBuffer);
    if (!int16.length) return;
    const float32 = new Float32Array(int16.length);
    for (let i = 0; i < int16.length; i++) {
      float32[i] = int16[i] / 0x8000;
    }
    const buf = playCtx.createBuffer(1, float32.length, TARGET_RATE);
    buf.copyToChannel(float32, 0);
    const node = playCtx.createBufferSource();
    node.buffer = buf;
    node.connect(playCtx.destination);
    const now = playCtx.currentTime;
    const startAt = Math.max(now + 0.02, nextPlayTime);
    node.start(startAt);
    nextPlayTime = startAt + buf.duration;
    activeSources.push(node);
    node.onended = () => {
      activeSources = activeSources.filter((s) => s !== node);
    };
  }

  function cancelAudio() {
    for (const node of activeSources) {
      try { node.stop(); } catch (_) {}
    }
    activeSources = [];
    if (playCtx) nextPlayTime = playCtx.currentTime;
  }

  function appendCaption({ text, meta, isPeer }) {
    const box = $('captions');
    const hint = box.querySelector('.empty-hint');
    if (hint) hint.remove();
    const card = document.createElement('div');
    card.className = `bubble ${isPeer ? 'peer' : 'self'}`;
    const p = document.createElement('p');
    p.textContent = text;
    const m = document.createElement('div');
    m.className = 'bubble-meta';
    m.textContent = meta;
    card.appendChild(p);
    card.appendChild(m);
    box.appendChild(card);
    box.scrollTop = box.scrollHeight;
  }

  function updateHud(hud) {
    if (!hud) return;
    if (hud.last) {
      const ms = hud.last.eos_to_first_audio_ms;
      const limit = hud.last.direction === 'direct' ? targets.direct : targets.translate;
      const el = $('hudLast');
      el.textContent = `${ms} ms${hud.last.speculative_hit ? ' ⚡' : ''}`;
      el.className = ms <= limit ? 'good' : (ms <= limit * 1.4 ? 'warn' : 'bad');
      const ttfa = $('hudTtfa');
      ttfa.textContent = `${hud.last.tts_ttfa_ms} ms`;
      ttfa.className = hud.last.tts_ttfa_ms <= targets.tts_ttfa ? 'good' : 'warn';
    }
    const fmt = (b) => b && b.count ? `${b.p50_ms}/${b.p95_ms} ms` : '—';
    $('hudDirect').textContent = fmt(hud.direct);
    $('hudTr').textContent = fmt(hud.translate);
  }

  async function startCall() {
    $('joinBtn').disabled = true;
    ensurePlayCtx();
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (err) {
      showToast('Microphone permission denied. HTTPS is required on mobile.');
      $('joinBtn').disabled = false;
      return;
    }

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
        targets = msg.targets_ms || targets;
        $('pairText').textContent = `${msg.src_lang} → ${msg.tgt_lang}${msg.direct_translate ? ' (direct STT)' : ''}`;
        $('gateToggle').checked = msg.gate_mode === 'aec+gate';
        setState('Listening', 'live');
        $('muteBtn').disabled = false;
        $('hangupBtn').disabled = false;
      } else if (msg.type === 'hearing') {
        // Never display source-script interim partials in the translated caption lane.
        const bar = $('hearingBar');
        bar.textContent = `Hearing (${msg.lang}): ${msg.text}`;
        bar.classList.remove('hidden');
      } else if (msg.type === 'caption') {
        $('hearingBar').classList.add('hidden');
        appendCaption({
          text: msg.tgt_text,
          meta: `${msg.role} · ${msg.tgt_lang}${msg.speculative ? ' · speculative' : ''}`,
          isPeer: true,
        });
      } else if (msg.type === 'caption_echo') {
        $('hearingBar').classList.add('hidden');
        appendCaption({
          text: msg.tgt_text,
          meta: `you sent → ${msg.is_final ? 'final' : 'speculative'}`,
          isPeer: false,
        });
      } else if (msg.type === 'cancel_audio') {
        cancelAudio();
      } else if (msg.type === 'latency') {
        updateHud(msg.hud);
      } else if (msg.type === 'state') {
        if (msg.status === 'playing') setState('Playing audio', 'playing');
        else if (msg.status === 'translating') setState('Translating…', 'translating');
        else setState('Listening', 'live');
      } else if (msg.type === 'gate') {
        $('gateMeta').textContent = `fwd ${msg.forwarded_frames} · drop ${msg.dropped_frames}`;
        if (msg.gated) setState(msg.muted ? 'Muted' : 'Echo gated', 'gated');
      } else if (msg.type === 'limit_reached') {
        showToast(msg.message);
        endCall();
      } else if (msg.type === 'error') {
        showToast(msg.message || 'Call error.');
      }
    };

    ws.onopen = () => {
      capCtx = new AudioContext();
      source = capCtx.createMediaStreamSource(stream);
      processor = capCtx.createScriptProcessor(2048, 1, 1);
      processor.onaudioprocess = (e) => {
        const pcm = downsampleToInt16(e.inputBuffer.getChannelData(0), capCtx.sampleRate, TARGET_RATE);
        pushPcmFrames(pcm);
      };
      source.connect(processor);
      processor.connect(capCtx.destination);
    };

    ws.onclose = () => {
      setState('Ended', 'idle');
      $('muteBtn').disabled = true;
      $('hangupBtn').disabled = true;
      $('joinBtn').disabled = false;
    };
  }

  function endCall() {
    cancelAudio();
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'hangup' }));
      setTimeout(() => ws && ws.close(), 150);
    }
    if (processor) { processor.disconnect(); processor = null; }
    if (source) { source.disconnect(); source = null; }
    if (capCtx) { capCtx.close().catch(() => {}); capCtx = null; }
    if (stream) { stream.getTracks().forEach((t) => t.stop()); stream = null; }
    setState('Ended', 'idle');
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

  $('joinBtn').onclick = startCall;
  $('hangupBtn').onclick = endCall;
  $('muteBtn').onclick = () => {
    muted = !muted;
    $('muteBtn').textContent = muted ? 'Unmute' : 'Mute';
    $('muteBtn').classList.toggle('muted', muted);
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'mute', value: muted }));
    }
  };
  $('gateToggle').onchange = () => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'gate_mode', mode: $('gateToggle').checked ? 'aec+gate' : 'aec_only' }));
    }
  };
})();
