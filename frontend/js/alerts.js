// Alert History & Workflow Manager
let allAlerts = [];

document.addEventListener('DOMContentLoaded', () => {
  if (document.getElementById('alerts-table-body')) {
    loadAlertsList();
    
    document.getElementById('filter-severity')?.addEventListener('change', filterAlerts);
    document.getElementById('filter-status')?.addEventListener('change', filterAlerts);
    document.getElementById('btn-export-csv')?.addEventListener('click', exportAlertsCSV);
  }
});

async function loadAlertsList() {
  try {
    const response = await fetch(`${API_BASE_URL}/alerts?limit=100`, {
      headers: { ...authHeaders() }
    });
    allAlerts = await response.json();
    renderAlerts(allAlerts);
  } catch (err) {
    showToast('Failed to load alerts: ' + err.message, 'danger');
  }
}

function renderAlerts(alertsList) {
  const tbody = document.getElementById('alerts-table-body');
  if (!tbody) return;

  if (alertsList.length === 0) {
    tbody.innerHTML = '<tr><td colspan="7" style="text-align:center;padding:2rem;color:var(--text-3);">No matching alerts found.</td></tr>';
    return;
  }

  tbody.innerHTML = alertsList.map(a => {
    const dateObj = new Date(a.timestamp);
    const dateStr = dateObj.toLocaleDateString() + ' ' + dateObj.toLocaleTimeString();
    const badgeClass = a.severity === 'CRITICAL' ? 'danger' : (a.severity === 'HIGH' ? 'danger' : (a.severity === 'WARNING' ? 'warning' : 'safe'));

    return `
      <tr>
        <td><code>${a.id}</code></td>
        <td><span class="badge badge-${badgeClass}">${a.severity}</span></td>
        <td>${a.source}</td>
        <td>
          <div><strong>Combined: ${(a.combined_score * 100).toFixed(0)}%</strong></div>
          <small style="color:var(--text-3)">Video: ${(a.video_score*100).toFixed(0)}% | Audio: ${(a.audio_score*100).toFixed(0)}%</small>
        </td>
        <td>${a.detected_classes.map(c => `<span class="badge" style="background:rgba(255,255,255,0.1);">${c}</span>`).join(' ')}</td>
        <td>${dateStr}</td>
        <td>
          <button class="btn btn-outline" style="padding:0.3rem 0.7rem;font-size:0.8rem;" onclick="openAlertModal('${a.id}')">
            ${a.resolved ? '✓ Resolved' : '⚙️ Review'}
          </button>
        </td>
      </tr>
    `;
  }).join('');
}

function filterAlerts() {
  const severity = document.getElementById('filter-severity').value;
  const status = document.getElementById('filter-status').value;

  let filtered = allAlerts;

  if (severity !== 'all') {
    filtered = filtered.filter(a => a.severity === severity);
  }

  if (status === 'active') {
    filtered = filtered.filter(a => !a.resolved);
  } else if (status === 'resolved') {
    filtered = filtered.filter(a => a.resolved);
  }

  renderAlerts(filtered);
}

function openAlertModal(alertId) {
  const alertItem = allAlerts.find(a => a.id === alertId);
  if (!alertItem) return;

  const modal = document.getElementById('alert-modal');
  document.getElementById('modal-alert-id').innerText = alertItem.id;
  document.getElementById('modal-alert-source').innerText = alertItem.source;
  document.getElementById('modal-alert-severity').innerText = alertItem.severity;
  document.getElementById('modal-alert-score').innerText = (alertItem.combined_score * 100).toFixed(1) + '%';
  document.getElementById('modal-alert-notes').value = alertItem.notes || '';
  document.getElementById('modal-alert-resolved').checked = alertItem.resolved;

  const thumbImg = document.getElementById('modal-alert-thumbnail');
  if (thumbImg) {
    if (alertItem.thumbnail_base64) {
      thumbImg.src = alertItem.thumbnail_base64;
      thumbImg.style.display = 'block';
    } else {
      thumbImg.style.display = 'none';
    }
  }

  document.getElementById('modal-save-btn').onclick = async () => {
    const isResolved = document.getElementById('modal-alert-resolved').checked;
    const notesText = document.getElementById('modal-alert-notes').value;

    try {
      const response = await fetch(`${API_BASE_URL}/alerts/${alertId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', ...authHeaders() },
        body: JSON.stringify({ resolved: isResolved, notes: notesText })
      });
      if (!response.ok) throw new Error('Update failed');
      
      showToast(`Alert ${alertId} updated.`, 'success');
      modal.classList.remove('active');
      loadAlertsList();
    } catch (e) {
      showToast(e.message, 'danger');
    }
  };

  modal.classList.add('active');
}

function closeAlertModal() {
  document.getElementById('alert-modal').classList.remove('active');
}

function exportAlertsCSV() {
  if (allAlerts.length === 0) return showToast('No alerts to export', 'warning');
  
  let csv = 'ID,Severity,Source,Combined Score,Video Score,Audio Score,Classes,Timestamp,Resolved\n';
  allAlerts.forEach(a => {
    csv += `"${a.id}","${a.severity}","${a.source}",${a.combined_score},${a.video_score},${a.audio_score},"${a.detected_classes.join(';')}",${a.timestamp},${a.resolved}\n`;
  });

  const blob = new Blob([csv], { type: 'text/csv' });
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `safesense_alert_report_${new Date().toISOString().slice(0,10)}.csv`;
  a.click();
  showToast('Alert report exported as CSV.', 'success');
}
