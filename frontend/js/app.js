// SafeSense — Global Application Controller
// Handles: API config, sidebar, auth state, clock, toasts

// The backend serves this frontend itself, so the API and WebSocket always
// live on the SAME origin (host + port) as the page. Deriving them from the
// page URL keeps Live Monitor working on any port, via a tunnel, or on LAN —
// the old code hardcoded port 8000 and the stream silently died otherwise.
const API_BASE_URL = '/api';

const WS_BASE_URL = (window.location.protocol === 'https:' ? 'wss://' : 'ws://')
  + window.location.host + '/ws/stream';

// ── Auth headers for protected API routes ──────────────────────
function authHeaders() {
  const token = localStorage.getItem('safesense_token');
  return token ? { 'Authorization': 'Bearer ' + token } : {};
}

// ── Toast Notifications ──────────────────────────────
function showToast(message, type = 'info') {
  let container = document.getElementById('toast-container');
  if (!container) {
    container = document.createElement('div');
    container.id = 'toast-container';
    container.className = 'toast-container';
    document.body.appendChild(container);
  }

  const toast = document.createElement('div');
  toast.className = 'toast';

  let icon = 'ℹ';
  let borderColor = 'var(--accent)';
  if (type === 'success') { icon = '✓'; borderColor = 'var(--green)'; }
  if (type === 'danger' || type === 'critical') { icon = '!'; borderColor = 'var(--red)'; }
  if (type === 'warning') { icon = '⚠'; borderColor = 'var(--amber)'; }

  toast.style.borderLeft = `3px solid ${borderColor}`;
  toast.innerHTML = `<span style="font-weight:600;opacity:0.7;font-size:0.9rem;">${icon}</span><div>${message}</div>`;

  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateX(100%)';
    toast.style.transition = 'all 0.2s ease';
    setTimeout(() => toast.remove(), 200);
  }, 4000);
}

// ── Initialize on DOM Ready ──────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  // Highlight active sidebar link
  const currentPath = window.location.pathname;
  document.querySelectorAll('.sidebar-link, .nav-link').forEach(link => {
    const href = link.getAttribute('href');
    if (href && (href === currentPath || currentPath.endsWith(href))) {
      link.classList.add('active');
    }
  });

  // Sidebar mobile toggle
  const sidebar = document.querySelector('.sidebar');
  const overlay = document.querySelector('.sidebar-overlay');
  const menuBtn = document.getElementById('mobile-menu-btn');

  if (menuBtn && sidebar) {
    menuBtn.addEventListener('click', () => {
      sidebar.classList.toggle('open');
      if (overlay) overlay.classList.toggle('active');
    });
  }
  if (overlay && sidebar) {
    overlay.addEventListener('click', () => {
      sidebar.classList.remove('open');
      overlay.classList.remove('active');
    });
  }

  // Live clock
  const clockEl = document.getElementById('topbar-clock');
  if (clockEl) {
    function updateClock() {
      const now = new Date();
      clockEl.textContent = now.toLocaleTimeString('en-IN', { hour12: false }) +
        ' · ' + now.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
    }
    updateClock();
    setInterval(updateClock, 1000);
  }

  // Auth state — sidebar footer
  const user = localStorage.getItem('safesense_user');
  const authFooter = document.getElementById('sidebar-auth-area');
  const navAuthBtn = document.getElementById('nav-auth-btn');

  if (authFooter) {
    if (user) {
      const u = JSON.parse(user);
      const initials = u.name.split(' ').map(n => n[0]).join('').toUpperCase().slice(0, 2);
      authFooter.innerHTML = `
        <div class="sidebar-footer-user">
          <div class="sidebar-footer-avatar">${initials}</div>
          <div>
            <div style="font-size:0.78rem;color:var(--text-1);font-weight:500;">${u.name}</div>
            <div style="font-size:0.65rem;color:var(--text-3);">${u.role || 'operator'}</div>
          </div>
        </div>
        <a href="#" id="sidebar-logout" class="sidebar-link" style="margin-top:0.3rem;font-size:0.75rem;color:var(--text-3);">
          <span class="sidebar-link-icon">⏻</span> Logout
        </a>
      `;
      document.getElementById('sidebar-logout')?.addEventListener('click', (e) => {
        e.preventDefault();
        localStorage.removeItem('safesense_token');
        localStorage.removeItem('safesense_user');
        showToast('Logged out.', 'info');
        setTimeout(() => window.location.href = 'login.html', 600);
      });
    } else {
      authFooter.innerHTML = `
        <a href="login.html" class="sidebar-link" style="font-size:0.78rem;">
          <span class="sidebar-link-icon">→</span> Login / Sign Up
        </a>
      `;
    }
  }

  // Legacy nav-auth-btn support (login page)
  if (navAuthBtn) {
    if (user) {
      const u = JSON.parse(user);
      navAuthBtn.innerHTML = `${u.name.split(' ')[0]}`;
      navAuthBtn.href = '#';
      navAuthBtn.onclick = (e) => {
        e.preventDefault();
        localStorage.removeItem('safesense_token');
        localStorage.removeItem('safesense_user');
        showToast('Logged out.', 'info');
        setTimeout(() => window.location.href = 'login.html', 600);
      };
    }
  }
});

// ── Sidebar status badge: verify against /health instead of hardcoding ──
// The markup ships as "System Operational"; this corrects it live. If the
// backend is down the badge honestly reports offline.
document.addEventListener('DOMContentLoaded', () => {
  const badges = document.querySelectorAll('.sidebar-status');
  if (!badges.length) return;
  const label = (k, fallback) => (typeof t === 'function' ? t(k) : fallback);
  badges.forEach(b => { b.innerHTML = '<span class="dot"></span> ' + label('sys_checking', 'Checking…'); });
  fetch('/health', { cache: 'no-store' })
    .then(r => { if (!r.ok) throw new Error('unhealthy'); return r.json(); })
    .then(() => {
      badges.forEach(b => { b.innerHTML = '<span class="dot"></span> ' + label('sys_operational', 'System Operational'); });
    })
    .catch(() => {
      badges.forEach(b => { b.innerHTML = '<span class="dot" style="background:var(--red);"></span> ' + label('sys_offline', 'System Offline'); });
    });
});
