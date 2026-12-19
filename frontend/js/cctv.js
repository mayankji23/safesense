// SafeSense CCTV / IP Camera Controller
// Connects to backend via WebSocket to stream RTSP/IP camera feeds

(function () {
  // Same-origin derivation (see app.js) — no hardcoded port.
  const CCTV_WS_URL = (window.location.protocol === 'https:' ? 'wss://' : 'ws://')
    + window.location.host + '/ws/cctv';

  let cctvSocket = null;
  let threatCount = 0;
  let lastThumbAt = 0; // throttle for thumbnail <img> swaps (rendering guard)

  // AUTO-RECONNECT (round-3): cross-network links (phone on mobile data,
  // Tailscale, venue WiFi) drop sockets that same-WiFi never does. The old
  // code just showed "Disconnected"/"Lost Connection" until a manual
  // Connect click, which read as "doesn't connect" in demos. Now: up to 3
  // automatic retries with growing waits (2s, 4s, 8s), reusing the last
  // camera URL. Manual Disconnect cancels everything. CAMERA_ERROR (bad
  // URL / camera refused at the backend) on a first manual connect is NOT
  // retried — that needs a human to fix the URL; during a reconnect chain
  // it simply counts as that attempt failing.
  let lastCameraUrl = '';
  let manualDisconnect = true;
  let reconnectAttempts = 0;
  let reconnectTimer = null;
  const MAX_RECONNECTS = 3;

  function setBadge(text, bg, color) {
    statusBadge.textContent = text;
    statusBadge.style.background = bg;
    statusBadge.style.color = color;
  }

  function scheduleReconnect() {
    if (manualDisconnect || !lastCameraUrl) return;
    if (reconnectTimer) return; // a retry is already queued
    if (reconnectAttempts >= MAX_RECONNECTS) {
      setBadge('Disconnected', 'rgba(100,116,139,0.3)', '#94a3b8');
      connectBtn.style.display = '';
      disconnectBtn.style.display = 'none';
      connectBtn.disabled = false;
      showToast('CCTV: could not reconnect after 3 tries. Check the phone stream, then tap Connect.', 'warning');
      return;
    }
    reconnectAttempts++;
    const delay = 2000 * Math.pow(2, reconnectAttempts - 1); // 2s, 4s, 8s
    setBadge(`Reconnecting… ${reconnectAttempts}/${MAX_RECONNECTS}`, 'rgba(245,158,11,0.3)', '#f59e0b');
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null;
      if (manualDisconnect) return;
      if (cctvSocket && cctvSocket.readyState === WebSocket.OPEN) {
        // Socket survived; the camera stream behind it died
        // (backend sent CAMERA_DISCONNECTED). Just ask it to start again.
        cctvSocket.send(JSON.stringify({
          action: 'start',
          url: lastCameraUrl,
          stream_id: 'cam_main'
        }));
      } else {
        connectCamera(lastCameraUrl, true);
      }
    }, delay);
  }

  // DOM elements
  const urlInput = document.getElementById('cctv-url');
  const connectBtn = document.getElementById('btn-connect-cctv');
  const disconnectBtn = document.getElementById('btn-disconnect-cctv');
  const statusBadge = document.getElementById('cctv-status-badge');
  const feedContainer = document.getElementById('cctv-feed-container');
  const cctvFrame = document.getElementById('cctv-frame');
  const severityBadge = document.getElementById('cctv-severity-badge');
  const scoreBadge = document.getElementById('cctv-score-badge');
  const framesEl = document.getElementById('cctv-frames');
  const personsEl = document.getElementById('cctv-persons');
  const threatsEl = document.getElementById('cctv-threats');
  const latencyEl = document.getElementById('cctv-latency');

  if (!connectBtn) return; // Not on monitor page

  // Quick preset buttons
  document.querySelectorAll('.cctv-preset').forEach(btn => {
    btn.addEventListener('click', () => {
      urlInput.value = btn.dataset.url;
    });
  });

  // Connect to CCTV camera
  connectBtn.addEventListener('click', () => {
    const url = urlInput.value.trim();
    if (!url) {
      showToast('Please enter a camera URL or select a preset.', 'warning');
      return;
    }
    manualDisconnect = false;
    reconnectAttempts = 0;
    connectCamera(url, false);
  });

  // Disconnect
  disconnectBtn.addEventListener('click', () => {
    disconnectCamera();
  });

  function connectCamera(url, isReconnect) {
    lastCameraUrl = url;
    if (cctvSocket && cctvSocket.readyState === WebSocket.OPEN) {
      cctvSocket.close();
    }

    setBadge(isReconnect ? `Reconnecting… ${reconnectAttempts}/${MAX_RECONNECTS}` : 'Connecting...',
      'rgba(245,158,11,0.3)', '#f59e0b');
    connectBtn.disabled = true;

    // Fresh counters per MANUAL connection (previously accumulated
    // forever). A reconnect continues the same demo segment, so its
    // threat count is kept.
    if (!isReconnect) {
      threatCount = 0;
      if (typeof threatsEl !== 'undefined' && threatsEl) threatsEl.textContent = '0';
    }

    // The CCTV endpoint requires a logged-in user (the server opens the
    // camera URL we send), so pass the JWT like stream.js does.
    const token = localStorage.getItem('safesense_token');
    const wsUrl = token ? CCTV_WS_URL + '?token=' + encodeURIComponent(token) : CCTV_WS_URL;
    cctvSocket = new WebSocket(wsUrl);

    cctvSocket.onopen = () => {
      // Send start command with camera URL
      cctvSocket.send(JSON.stringify({
        action: 'start',
        url: url,
        stream_id: 'cam_main'
      }));
    };

    cctvSocket.onmessage = (event) => {
      const data = JSON.parse(event.data);
      handleCCTVMessage(data);
    };

    cctvSocket.onerror = (err) => {
      // Browsers always follow onerror with onclose; the reconnect (or
      // the final give-up message) is handled there, once.
      console.error('CCTV WebSocket error:', err);
    };

    cctvSocket.onclose = (event) => {
      // 4401 = server rejected our login token. Retrying with the same
      // token cannot help — stop and tell the user to log in again.
      if (event && event.code === 4401) {
        manualDisconnect = true;
        setBadge('Login required', 'rgba(239,68,68,0.3)', '#ef4444');
        connectBtn.style.display = '';
        disconnectBtn.style.display = 'none';
        connectBtn.disabled = false;
        showToast('Session expired — please log in again to use CCTV.', 'error');
        return;
      }
      if (!manualDisconnect && lastCameraUrl) {
        scheduleReconnect();
        return;
      }
      setBadge('Disconnected', 'rgba(100,116,139,0.3)', '#94a3b8');
      connectBtn.style.display = '';
      disconnectBtn.style.display = 'none';
      connectBtn.disabled = false;
    };
  }

  function disconnectCamera() {
    manualDisconnect = true;
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    reconnectAttempts = 0;
    if (cctvSocket && cctvSocket.readyState === WebSocket.OPEN) {
      try {
        cctvSocket.send(JSON.stringify({ action: 'stop', stream_id: 'cam_main' }));
      } catch (e) { /* socket already closing */ }
      cctvSocket.close();
    }
    feedContainer.style.display = 'none';
    setBadge('Disconnected', 'rgba(100,116,139,0.3)', '#94a3b8');
    connectBtn.style.display = '';
    disconnectBtn.style.display = 'none';
    showToast('CCTV camera disconnected.', 'info');
  }

  function handleCCTVMessage(data) {
    switch (data.type) {
      case 'CAMERA_CONNECTED':
        reconnectAttempts = 0; // healthy again — future drops get a fresh budget
        statusBadge.textContent = `Connected (${data.resolution})`;
        statusBadge.style.background = 'rgba(16,185,129,0.3)';
        statusBadge.style.color = '#34d399';
        feedContainer.style.display = 'block';
        connectBtn.style.display = 'none';
        disconnectBtn.style.display = '';
        connectBtn.disabled = false;
        showToast(`Camera connected: ${data.camera} (${data.resolution})`, 'success');
        break;

      case 'CAMERA_DETECTION':
        // Update live feed frame. The server now sends thumbnails at ~2/sec
        // (not every frame) — and as a second guard we never swap the image
        // more than twice a second, so the view can't stutter.
        if (data.thumbnail) {
          const now = performance.now();
          if (now - lastThumbAt > 500) {
            lastThumbAt = now;
            cctvFrame.src = data.thumbnail;
          }
        }

        // Update score display
        const score = data.combined_score || 0;
        scoreBadge.textContent = `Score: ${score.toFixed(2)}`;

        // Update severity badge
        const severity = data.severity || 'NORMAL';
        severityBadge.textContent = severity;
        severityBadge.className = 'badge';
        if (severity === 'CRITICAL') {
          severityBadge.classList.add('badge-critical');
        } else if (severity === 'HIGH') {
          severityBadge.classList.add('badge-danger');
        } else if (severity === 'WARNING') {
          severityBadge.classList.add('badge-warning');
        } else {
          severityBadge.classList.add('badge-safe');
        }

        // Update stats
        framesEl.textContent = data.frame_number || 0;
        personsEl.textContent = data.persons || 0;
        latencyEl.textContent = (data.latency_ms || 0) + 'ms';

        // Track threats
        if (data.is_alert) {
          threatCount++;
          threatsEl.textContent = threatCount;
          if (severity === 'CRITICAL' || severity === 'HIGH') {
            showToast(`CCTV Alert: ${severity} - ${(data.detected_classes || []).join(', ')}`, 'critical');
          }
        }
        break;

      case 'CAMERA_ERROR':
        // Camera refused/unreachable at the backend. On the FIRST
        // (manual) connect this is final — the URL needs a human look,
        // and retrying would only delay the real error. But during an
        // auto-reconnect chain, a refused open is just that attempt
        // failing: count it and try again until the 3-try budget ends.
        if (!manualDisconnect && reconnectAttempts > 0 && reconnectAttempts < MAX_RECONNECTS) {
          scheduleReconnect();
          break;
        }
        if (reconnectTimer) {
          clearTimeout(reconnectTimer);
          reconnectTimer = null;
        }
        reconnectAttempts = MAX_RECONNECTS;
        setBadge('Error', 'rgba(239,68,68,0.3)', '#f87171');
        connectBtn.style.display = '';
        disconnectBtn.style.display = 'none';
        connectBtn.disabled = false;
        showToast(`Camera error: ${data.error}`, 'danger');
        break;

      case 'CAMERA_DISCONNECTED':
        // Backend already retried the camera once and gave up; the
        // WebSocket itself is still open. Auto-retry instead of sitting
        // on a dead "Lost Connection" badge (round-3 fix).
        showToast(`Camera disconnected: ${data.error || 'Connection lost'}`, 'warning');
        scheduleReconnect();
        break;

      case 'CAMERA_STOPPED':
        feedContainer.style.display = 'none';
        statusBadge.textContent = 'Stopped';
        break;
    }
  }
})();
