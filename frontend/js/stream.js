// Live Video & Audio Detection Stream Controller
let ws = null;
let mediaStream = null;
let videoElement = null;
let canvasElement = null;
let audioContext = null;
let analyser = null;
let isStreaming = false;

// Reused offscreen canvas for frame capture — creating a new canvas per
// frame (15/sec) churns the garbage collector and stutters the page.
let frameCanvas = null;
function getFrameCanvas() {
  if (!frameCanvas) {
    frameCanvas = document.createElement('canvas');
    frameCanvas.width = 320;
    frameCanvas.height = 240;
  }
  return frameCanvas;
}

// Alert toasts are rate-limited: during sustained motion every result is an
// alert, and a toast per result stacks up and janks the page. Repeats are
// throttled; a severity *escalation* always notifies immediately.
let lastAlertToastAt = 0;
let lastAlertSeverity = '';

document.addEventListener('DOMContentLoaded', () => {
  videoElement = document.getElementById('webcam-feed');
  canvasElement = document.getElementById('overlay-canvas');

  const startBtn = document.getElementById('btn-start-stream');
  const stopBtn = document.getElementById('btn-stop-stream');

  if (startBtn) startBtn.addEventListener('click', startMonitoring);
  if (stopBtn) stopBtn.addEventListener('click', stopMonitoring);
});

async function startMonitoring() {
  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({
      video: { width: 640, height: 480, frameRate: 15 },
      audio: true
    });

    if (videoElement) {
      videoElement.srcObject = mediaStream;
      videoElement.play();
    }

    // Setup Web Audio API spectrum visualizer
    setupAudioSpectrum(mediaStream);

    // Initialize WebSocket
    connectWebSocket();

    // Start microphone capture: 16kHz mono PCM chunks sent alongside frames,
    // so the server fuses REAL audio + video (previously audio was never sent)
    setupAudioCapture(mediaStream);

    isStreaming = true;
    document.getElementById('btn-start-stream').style.display = 'none';
    document.getElementById('btn-stop-stream').style.display = 'inline-flex';
    document.getElementById('stream-status-dot').className = 'status-dot';
    document.getElementById('stream-status-text').innerText = 'LIVE STREAMING';

    showToast('Live camera & microphone feed active.', 'success');

    // Start frame transmission loop (15 FPS)
    sendFrameLoop();
  } catch (err) {
    showToast('Camera/Microphone permission denied: ' + err.message, 'danger');
  }
}

function stopMonitoring() {
  isStreaming = false;
  if (audioProcessor) {
    try { audioProcessor.disconnect(); } catch (e) {}
    audioProcessor = null;
  }
  if (mediaStream) {
    mediaStream.getTracks().forEach(track => track.stop());
  }
  if (ws) {
    ws.close();
  }
  setLiveTag(false);

  // Release the spectrum visualizer's AudioContext (browsers cap ~6).
  if (typeof audioContext !== 'undefined' && audioContext) {
    try { audioContext.close(); } catch (e) {}
    audioContext = null;
  }

  document.getElementById('btn-start-stream').style.display = 'inline-flex';
  document.getElementById('btn-stop-stream').style.display = 'none';
  document.getElementById('stream-status-dot').className = 'status-dot warning';
  document.getElementById('stream-status-text').innerText = 'STANDBY';

  showToast('Monitoring feed stopped.', 'info');
}

function connectWebSocket() {
  // Attach JWT if the user is logged in (server validates it when present)
  const token = localStorage.getItem('safesense_token');
  const url = token ? WS_BASE_URL + '?token=' + encodeURIComponent(token) : WS_BASE_URL;
  ws = new WebSocket(url);

  ws.onopen = () => {
    console.log('Connected to SafeSense WebSocket AI Engine.');
    setLiveTag(true);
    const st = document.getElementById('stream-status-text');
    if (st) st.innerText = 'LIVE STREAMING';
  };

  ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    if (data.type === 'DETECTION_RESULT') {
      updateThreatUI(data);
    }
  };

  ws.onerror = (err) => console.error('WS Error:', err);

  // If the server restarts mid-demo, show it and reconnect instead of
  // silently sitting on a stale "LIVE STREAMING" label.
  ws.onclose = () => {
    setLiveTag(false);
    const st = document.getElementById('stream-status-text');
    if (st) st.innerText = 'DISCONNECTED — retrying…';
    const dot = document.getElementById('stream-status-dot');
    if (dot) dot.className = 'status-dot warning';
    if (isStreaming) {
      setTimeout(() => { if (isStreaming && (!ws || ws.readyState === WebSocket.CLOSED)) connectWebSocket(); }, 3000);
    }
  };
}

// LIVE badge on the monitor page (was never toggled — dead element before).
function setLiveTag(on) {
  const tag = document.getElementById('live-tag');
  if (tag) tag.style.display = on ? 'inline-block' : 'none';
}

// Fusion weights come from the Settings page (saved to localStorage).
// The sliders only exist on settings.html — reading them here always
// fell back to defaults, so saved settings never affected the stream.
function getFusionWeights() {
  try {
    const s = JSON.parse(localStorage.getItem('safesense_settings') || '{}');
    const v = parseFloat(s.video_weight);
    const a = parseFloat(s.audio_weight);
    const t = parseFloat(s.alert_threshold);
    return {
      video: Number.isFinite(v) ? v : 0.6,
      audio: Number.isFinite(a) ? a : 0.4,
      threshold: Number.isFinite(t) ? t : 0.70
    };
  } catch (e) {
    return { video: 0.6, audio: 0.4, threshold: 0.70 };
  }
}

function sendFrameLoop() {
  if (!isStreaming) return;

  if (ws && ws.readyState === WebSocket.OPEN && videoElement && videoElement.videoWidth > 0) {
    const offscreenCanvas = getFrameCanvas();
    const ctx = offscreenCanvas.getContext('2d');
    ctx.drawImage(videoElement, 0, 0, 320, 240);

    const frameBase64 = offscreenCanvas.toDataURL('image/jpeg', 0.6);

    ws.send(JSON.stringify({
      video_frame: frameBase64,
      weights: getFusionWeights()
    }));
  }

  setTimeout(sendFrameLoop, 1000 / 15); // ~15 FPS
}

function updateThreatUI(data) {
  const combined = data.combined_score;
  const videoScore = data.video_score;
  const audioScore = data.audio_score;
  const severity = data.severity;

  // Update Threat Gauge
  const gaugeVal = document.getElementById('gauge-score-value');
  const gaugeCircle = document.getElementById('gauge-circle-ring');
  const severityBadge = document.getElementById('severity-badge');

  if (gaugeVal) gaugeVal.innerText = (combined * 100).toFixed(1) + '%';
  if (gaugeCircle) {
    // Score sweep ring: fills proportionally to the threat score and takes
    // the severity color. (Previously referenced undefined CSS variables and
    // ignored the score entirely, so the ring never changed.)
    const deg = Math.round(combined * 360);
    const color = combined >= 0.7 ? 'var(--red)' : combined >= 0.45 ? 'var(--amber)' : 'var(--green)';
    gaugeCircle.style.background = `conic-gradient(${color} 0deg, ${color} ${deg}deg, rgba(255,255,255,0.08) ${deg}deg 360deg)`;
  }

  // Update progress bars
  const vBar = document.getElementById('video-score-bar');
  const aBar = document.getElementById('audio-score-bar');
  if (vBar) vBar.style.width = (videoScore * 100) + '%';
  if (aBar) aBar.style.width = (audioScore * 100) + '%';

  const vText = document.getElementById('video-score-text');
  const aText = document.getElementById('audio-score-text');
  if (vText) vText.innerText = (videoScore * 100).toFixed(0) + '%';
  if (aText) aText.innerText = (audioScore * 100).toFixed(0) + '%';

  // Badge updates
  if (severityBadge) {
    severityBadge.className = `badge badge-${severity.toLowerCase() === 'critical' || severity.toLowerCase() === 'high' ? 'danger' : (severity.toLowerCase() === 'warning' ? 'warning' : 'safe')}`;
    severityBadge.innerText = severity;
  }

  // Detected classes list
  const classList = document.getElementById('detected-classes-list');
  if (classList) {
    if (data.detected_classes && data.detected_classes.length > 0) {
      classList.innerHTML = data.detected_classes.map(c => `<span class="badge badge-danger">🚨 ${c.replace('_', ' ')}</span>`).join(' ');
    } else {
      classList.innerHTML = '<span class="badge badge-safe">✓ Normal Activity</span>';
    }
  }

  // Overlay bounding box simulation on canvas
  drawOverlayBoxes(data);

  // Trigger alert notification on critical threat (rate-limited — see header)
  if (data.is_alert) {
    const now = Date.now();
    const sev = (data.severity || '').toUpperCase();
    if (now - lastAlertToastAt > 8000 || (sev && sev !== lastAlertSeverity)) {
      lastAlertToastAt = now;
      lastAlertSeverity = sev;
      showToast(`CRITICAL THREAT DETECTED: Score ${(combined*100).toFixed(0)}%! Classes: ${data.detected_classes.join(', ')}`, 'danger');
    }
  }
}

function drawOverlayBoxes(data) {
  if (!canvasElement || !videoElement) return;
  // Resizing a canvas reallocates its backing store — only do it when the
  // video dimensions actually changed, not on every detection result.
  const targetW = videoElement.videoWidth || 640;
  const targetH = videoElement.videoHeight || 480;
  if (canvasElement.width !== targetW || canvasElement.height !== targetH) {
    canvasElement.width = targetW;
    canvasElement.height = targetH;
  }

  const ctx = canvasElement.getContext('2d');
  ctx.clearRect(0, 0, canvasElement.width, canvasElement.height);

  const boxes = data.bboxes || [];
  // Server reports boxes in the coordinates of the frame it analyzed
  const srcW = data.frame_w || 320;
  const srcH = data.frame_h || 240;
  const sx = canvasElement.width / srcW;
  const sy = canvasElement.height / srcH;

  if (boxes.length > 0) {
    // Real AI bounding boxes from the server
    boxes.forEach(b => {
      const isThreat = b.threat === true;
      ctx.strokeStyle = isThreat ? '#ef4444' : '#38bdf8';
      ctx.lineWidth = 2;
      ctx.strokeRect(b.x1 * sx, b.y1 * sy, (b.x2 - b.x1) * sx, (b.y2 - b.y1) * sy);
      ctx.fillStyle = isThreat ? '#ef4444' : '#38bdf8';
      ctx.font = '13px Outfit, sans-serif';
      const label = (b.class || 'object') +
        (b.confidence != null ? ' ' + Math.round(b.confidence * 100) + '%' : '');
      ctx.fillText(label, b.x1 * sx, Math.max(14, b.y1 * sy - 5));
    });
  } else if (data.video_score > 0.40) {
    // Fallback indicator when the detector returned no boxes
    ctx.strokeStyle = data.combined_score > 0.70 ? '#ef4444' : '#f59e0b';
    ctx.lineWidth = 3;
    ctx.strokeRect(100, 80, canvasElement.width - 200, canvasElement.height - 160);

    ctx.fillStyle = data.combined_score > 0.70 ? '#ef4444' : '#f59e0b';
    ctx.font = '16px Outfit, sans-serif';
    ctx.fillText(`AI Vision Detection: ${(data.video_score*100).toFixed(0)}%`, 110, 70);
  }
}

// ── Microphone capture: 16kHz mono PCM → base64 audio_chunk ──────────
// The server expects raw PCM16 @16kHz mono (see yamnet_audio_detector).
// MediaRecorder outputs compressed webm/opus, which the server cannot decode,
// so we capture raw samples with the Web Audio API and downsample manually.
let audioProcessor = null;

function setupAudioCapture(stream) {
  try {
    if (!audioContext) audioContext = new (window.AudioContext || window.webkitAudioContext)();
    if (audioContext.state === 'suspended') audioContext.resume();

    const source = audioContext.createMediaStreamSource(stream);
    audioProcessor = audioContext.createScriptProcessor(4096, 1, 1);
    // Zero-gain sink: keeps the processor running without audible output
    const sink = audioContext.createGain();
    sink.gain.value = 0;

    let pcmFloat = [];

    audioProcessor.onaudioprocess = (e) => {
      if (!isStreaming) return;
      const input = e.inputBuffer.getChannelData(0);
      const down = downsampleBuffer(input, e.inputBuffer.sampleRate, 16000);
      for (let i = 0; i < down.length; i++) pcmFloat.push(down[i]);

      // Ship ~1 second (16000 samples) of PCM per WebSocket message
      while (pcmFloat.length >= 16000) {
        const chunk = pcmFloat.slice(0, 16000);
        pcmFloat = pcmFloat.slice(16000);
        const pcm16 = floatTo16BitPCM(chunk);
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({
            audio_chunk: base64EncodeBytes(new Uint8Array(pcm16.buffer))
          }));
        }
      }
    };

    source.connect(audioProcessor);
    audioProcessor.connect(sink);
    sink.connect(audioContext.destination);
    console.log('Microphone PCM capture active (16kHz mono).');
  } catch (err) {
    console.error('Audio capture setup failed:', err);
  }
}

function downsampleBuffer(buffer, fromRate, toRate) {
  if (fromRate === toRate) return buffer;
  const ratio = fromRate / toRate;
  const newLen = Math.floor(buffer.length / ratio);
  const out = new Float32Array(newLen);
  for (let i = 0; i < newLen; i++) out[i] = buffer[Math.floor(i * ratio)];
  return out;
}

function floatTo16BitPCM(floatArr) {
  const out = new Int16Array(floatArr.length);
  for (let i = 0; i < floatArr.length; i++) {
    const s = Math.max(-1, Math.min(1, floatArr[i]));
    out[i] = s < 0 ? s * 0x8000 : s * 0x7FFF;
  }
  return out;
}

function base64EncodeBytes(bytes) {
  let binary = '';
  const CHUNK = 8192;
  for (let i = 0; i < bytes.length; i += CHUNK) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + CHUNK));
  }
  return btoa(binary);
}

function setupAudioSpectrum(stream) {
  try {
    audioContext = new (window.AudioContext || window.webkitAudioContext)();
    const source = audioContext.createMediaStreamSource(stream);
    analyser = audioContext.createAnalyser();
    analyser.fftSize = 64;
    source.connect(analyser);

    const canvas = document.getElementById('audio-wave-canvas');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const bufferLength = analyser.frequencyBinCount;
    const dataArray = new Uint8Array(bufferLength);

    function drawWave() {
      if (!isStreaming) return;
      requestAnimationFrame(drawWave);
      analyser.getByteFrequencyData(dataArray);

      ctx.clearRect(0, 0, canvas.width, canvas.height);
      const barWidth = (canvas.width / bufferLength) * 2.5;
      let x = 0;

      for (let i = 0; i < bufferLength; i++) {
        const barHeight = (dataArray[i] / 255) * canvas.height;
        ctx.fillStyle = dataArray[i] > 180 ? '#ef4444' : '#06b6d4';
        ctx.fillRect(x, canvas.height - barHeight, barWidth, barHeight);
        x += barWidth + 2;
      }
    }
    drawWave();
  } catch (e) {
    console.error('Audio visualizer error:', e);
  }
}
