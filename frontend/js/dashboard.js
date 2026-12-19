// Dashboard Stats & Analytics Handler
document.addEventListener('DOMContentLoaded', () => {
  if (document.getElementById('stat-total-alerts')) {
    loadDashboardAnalytics();
    setInterval(loadDashboardAnalytics, 5000); // Auto refresh every 5 sec
  }
});

async function loadDashboardAnalytics() {
  try {
    const response = await fetch(`${API_BASE_URL}/analytics/summary`, {
      headers: { ...authHeaders() }
    });
    // Logged out (or expired token) -> placeholders, never "undefined".
    if (!response.ok) {
      setDashboardPlaceholders();
      return;
    }
    const data = await response.json();

    document.getElementById('stat-total-alerts').innerText = data.total_alerts;
    document.getElementById('stat-active-alerts').innerText = data.active_alerts;
    document.getElementById('stat-resolved-alerts').innerText = data.resolved_alerts;
    document.getElementById('stat-critical-alerts').innerText = data.severity_breakdown.CRITICAL;

    document.getElementById('stat-avg-video').innerText = (data.avg_confidence.video * 100).toFixed(1) + '%';
    document.getElementById('stat-avg-audio').innerText = (data.avg_confidence.audio * 100).toFixed(1) + '%';
    document.getElementById('stat-avg-fused').innerText = (data.avg_confidence.fused * 100).toFixed(1) + '%';

    // Honest model labels: reflect what the backend is actually running
    // (e.g. "dsp-fallback" when YAMNet isn't installed), never a hardcoded name.
    const sys = data.system_status || {};
    const vm = document.getElementById('label-video-model');
    const am = document.getElementById('label-audio-model');
    if (vm && sys.video_stream) vm.innerText = sys.video_stream.replace('ONLINE (', '').replace(')', '');
    if (am && sys.audio_stream) am.innerText = sys.audio_stream.replace('ONLINE (', '').replace(')', '');

    renderRecentAlertsTable();
  } catch (err) {
    console.error('Error fetching analytics:', err);
    setDashboardPlaceholders();
  }
}

// Placeholders for logged-out / backend-error states (avoids "undefined").
function setDashboardPlaceholders() {
  ['stat-total-alerts', 'stat-active-alerts', 'stat-resolved-alerts', 'stat-critical-alerts']
    .forEach(id => { const el = document.getElementById(id); if (el) el.innerText = '—'; });
  ['stat-avg-video', 'stat-avg-audio', 'stat-avg-fused']
    .forEach(id => { const el = document.getElementById(id); if (el) el.innerText = '—'; });
  const tbody = document.getElementById('dashboard-recent-alerts-body');
  if (tbody) tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-3);">Log in to view analytics.</td></tr>';
}

async function renderRecentAlertsTable() {
  const tbody = document.getElementById('dashboard-recent-alerts-body');
  if (!tbody) return;

  try {
    const response = await fetch(`${API_BASE_URL}/alerts?limit=5`, {
      headers: { ...authHeaders() }
    });
    if (!response.ok) return;
    const alerts = await response.json();

    if (!Array.isArray(alerts) || alerts.length === 0) {
      tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-3);">No incident alerts logged yet.</td></tr>';
      return;
    }

    tbody.innerHTML = alerts.map(a => {
      const timeStr = new Date(a.timestamp).toLocaleTimeString();
      const badgeClass = a.severity === 'CRITICAL' ? 'danger' : (a.severity === 'HIGH' ? 'warning' : 'safe');
      
      return `
        <tr>
          <td><strong>${a.id}</strong></td>
          <td>${a.source}</td>
          <td><span class="badge badge-${badgeClass}">${a.severity}</span></td>
          <td><strong>${(a.combined_score * 100).toFixed(1)}%</strong></td>
          <td>${a.detected_classes.join(', ') || 'N/A'}</td>
          <td>${timeStr}</td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    console.error('Error rendering alerts table:', err);
  }
}
