const TRANSLATIONS = {
  en: {
    // Navigation
    nav_home: 'Home',
    nav_dashboard: 'Dashboard', 
    nav_monitor: 'Live Monitor',
    nav_alerts: 'Alerts',
    nav_upload: 'Upload Analysis',
    nav_safety: 'Women Safety',
    nav_settings: 'Settings',
    nav_login: 'Login / Sign Up',
    nav_command: 'Command Center',
    sec_operations: 'Operations',
    sec_analysis: 'Analysis',
    sec_safety: 'Safety',
    sys_operational: 'System Operational',
    sys_offline: 'System Offline',
    sys_checking: 'Checking…',
    
    // Common
    brand_name: 'SafeSense AI',
    
    // Dashboard
    dash_title: 'SafeSense Command Center',
    dash_total_alerts: 'Total Alerts',
    dash_active_alerts: 'Active Threats',
    dash_critical: 'Critical Incidents',
    dash_resolved: 'Resolved Cases',
    dash_avg_video: 'Avg Video Confidence',
    dash_avg_audio: 'Avg Audio Confidence', 
    dash_fused_score: 'Fused Threat Score',
    dash_recent: 'Recent Threat Activity',
    
    // Monitor
    mon_title: 'Live AI Monitoring Suite',
    mon_video_feed: 'Video Feed',
    mon_audio_spectrum: 'Audio Spectrum',
    mon_threat_level: 'Threat Level',
    mon_start: 'Start Monitoring',
    mon_stop: 'Stop Monitoring',
    
    // Alerts
    alerts_title: 'Incident & Threat History',
    alerts_filter_all: 'All',
    alerts_filter_active: 'Active',
    alerts_filter_resolved: 'Resolved',
    alerts_export: 'Export CSV Report',
    alerts_severity: 'Severity',
    alerts_type: 'Type',
    alerts_score: 'Score',
    alerts_time: 'Timestamp',
    alerts_status: 'Status',
    alerts_actions: 'Actions',
    
    // Threat categories
    cat_violence: 'Violence Detected',
    cat_scream: 'Scream Detected',
    cat_gunshot: 'Gunshot Detected',
    cat_glass: 'Glass Breaking',
    cat_explosion: 'Explosion',
    cat_weapon: 'Weapon Detected',
    cat_fight: 'Physical Altercation',
    
    // Severity
    sev_critical: 'CRITICAL',
    sev_high: 'HIGH',
    sev_warning: 'WARNING',
    sev_normal: 'NORMAL',
    sev_safe: 'Safe',
    
    // Safety
    safety_title: 'Women Safety Mode',
    safety_subtitle: 'AI-powered personal safety with instant SOS alerts',
    safety_sos: 'SOS',
    safety_sos_sent: 'SOS SENT',
    safety_audio_monitoring: 'Audio Monitoring',
    safety_gps_location: 'GPS Location',
    safety_alert_status: 'Alert Status',
    safety_emergency_contacts: 'Emergency Contacts',
    safety_add_contact: 'Add Contact',
    safety_scream_detection: 'Scream Detection',
    safety_shake_alert: 'Shake to Alert',
    safety_location_sharing: 'Location Sharing',
    
    // Settings
    settings_title: 'Model & Sensitivity Settings',
    settings_save: 'Save Settings Configuration',
    settings_video_weight: 'Video Modality Weight',
    settings_audio_weight: 'Audio Modality Weight',
    settings_threshold: 'Critical Alert Trigger Threshold',
    settings_sms_title: 'SMS/WhatsApp Alert Configuration',
    settings_phone: 'Alert Phone Number',
    settings_sms_toggle: 'Enable SMS Alerts',
    
    // Upload
    upload_title: 'Upload Media for AI Analysis',
    upload_drag: 'Drag & drop video or audio files here',
    upload_analyze: 'Analyze',
    
    // Footer
    footer_text: 'SafeSense — Audio and Video Based Violence and Distress Detection System',
    
    // Language toggle
    lang_toggle: 'हिंदी'
  },
  hi: {
    // Navigation  
    nav_home: 'होम',
    nav_dashboard: 'डैशबोर्ड',
    nav_monitor: 'लाइव मॉनिटर',
    nav_alerts: 'अलर्ट',
    nav_upload: 'अपलोड विश्लेषण',
    nav_safety: 'महिला सुरक्षा',
    nav_settings: 'सेटिंग्स',
    nav_login: 'लॉगिन / साइन अप',
    nav_command: 'कमांड सेंटर',
    sec_operations: 'संचालन',
    sec_analysis: 'विश्लेषण',
    sec_safety: 'सुरक्षा',
    sys_operational: 'सिस्टम चालू है',
    sys_offline: 'सिस्टम बंद है',
    sys_checking: 'जाँच हो रही…',
    
    brand_name: 'सेफसेंस AI',
    
    // Dashboard
    dash_title: 'सेफसेंस कमांड सेंटर',
    dash_total_alerts: 'कुल अलर्ट',
    dash_active_alerts: 'सक्रिय खतरे',
    dash_critical: 'गंभीर घटनाएं',
    dash_resolved: 'हल किए गए मामले',
    dash_avg_video: 'औसत वीडियो विश्वास',
    dash_avg_audio: 'औसत ऑडियो विश्वास',
    dash_fused_score: 'संयुक्त खतरा स्कोर',
    dash_recent: 'हालिया खतरे की गतिविधि',
    
    // Monitor
    mon_title: 'लाइव AI निगरानी सूट',
    mon_video_feed: 'वीडियो फीड',
    mon_audio_spectrum: 'ऑडियो स्पेक्ट्रम',
    mon_threat_level: 'खतरे का स्तर',
    mon_start: 'निगरानी शुरू करें',
    mon_stop: 'निगरानी बंद करें',
    
    // Alerts
    alerts_title: 'घटना और खतरा इतिहास',
    alerts_filter_all: 'सभी',
    alerts_filter_active: 'सक्रिय',
    alerts_filter_resolved: 'हल किया',
    alerts_export: 'CSV रिपोर्ट डाउनलोड',
    alerts_severity: 'गंभीरता',
    alerts_type: 'प्रकार',
    alerts_score: 'स्कोर',
    alerts_time: 'समय',
    alerts_status: 'स्थिति',
    alerts_actions: 'कार्रवाई',
    
    // Threat categories
    cat_violence: 'हिंसा का पता चला',
    cat_scream: 'चीख का पता चला',
    cat_gunshot: 'गोली की आवाज़',
    cat_glass: 'कांच टूटना',
    cat_explosion: 'विस्फोट',
    cat_weapon: 'हथियार का पता चला',
    cat_fight: 'शारीरिक हमला',
    
    // Severity
    sev_critical: 'गंभीर',
    sev_high: 'उच्च',
    sev_warning: 'चेतावनी',
    sev_normal: 'सामान्य',
    sev_safe: 'सुरक्षित',
    
    // Safety
    safety_title: 'महिला सुरक्षा मोड',
    safety_subtitle: 'AI-संचालित व्यक्तिगत सुरक्षा तत्काल SOS अलर्ट के साथ',
    safety_sos: 'SOS',
    safety_sos_sent: 'SOS भेजा गया',
    safety_audio_monitoring: 'ऑडियो निगरानी',
    safety_gps_location: 'GPS स्थान',
    safety_alert_status: 'अलर्ट स्थिति',
    safety_emergency_contacts: 'आपातकालीन संपर्क',
    safety_add_contact: 'संपर्क जोड़ें',
    safety_scream_detection: 'चीख का पता लगाना',
    safety_shake_alert: 'हिलाकर अलर्ट',
    safety_location_sharing: 'स्थान साझा करना',
    
    // Settings
    settings_title: 'मॉडल और संवेदनशीलता सेटिंग्स',
    settings_save: 'सेटिंग्स सहेजें',
    settings_video_weight: 'वीडियो मॉडालिटी वेट',
    settings_audio_weight: 'ऑडियो मॉडालिटी वेट',
    settings_threshold: 'गंभीर अलर्ट ट्रिगर सीमा',
    settings_sms_title: 'SMS/WhatsApp अलर्ट कॉन्फ़िगरेशन',
    settings_phone: 'अलर्ट फ़ोन नंबर',
    settings_sms_toggle: 'SMS अलर्ट सक्षम करें',
    
    // Upload
    upload_title: 'AI विश्लेषण के लिए मीडिया अपलोड करें',
    upload_drag: 'वीडियो या ऑडियो फ़ाइलें यहां खींचें और छोड़ें',
    upload_analyze: 'विश्लेषण करें',
    
    // Footer
    footer_text: 'सेफसेंस — ऑडियो और वीडियो आधारित हिंसा और संकट पहचान प्रणाली',
    
    // Language toggle
    lang_toggle: 'English'
  }
};

const LANG_KEY = 'safesense_language';

/**
 * Get current language from localStorage, default 'en'
 */
function getCurrentLanguage() {
  return localStorage.getItem(LANG_KEY) || 'en';
}

/**
 * Set language and translate all elements
 */
function setLanguage(lang) {
  if (lang !== 'en' && lang !== 'hi') {
    lang = 'en';
  }
  localStorage.setItem(LANG_KEY, lang);
  applyTranslations();
  updateToggleButton(lang);
}

/**
 * Toggle between 'en' and 'hi'
 */
function toggleLanguage() {
  const current = getCurrentLanguage();
  const nextLang = current === 'en' ? 'hi' : 'en';
  setLanguage(nextLang);
}

/**
 * Get translation for a key
 */
function t(key) {
  const lang = getCurrentLanguage();
  return TRANSLATIONS[lang][key] || TRANSLATIONS['en'][key] || key;
}

/**
 * Apply translations to all elements with data-lang attribute
 */
function applyTranslations() {
  const elements = document.querySelectorAll('[data-lang]');
  elements.forEach(el => {
    const key = el.getAttribute('data-lang');
    if (key) {
      // Check if it's an input or standard element to handle placeholders if needed
      if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') {
        el.placeholder = t(key);
      } else {
        el.textContent = t(key);
      }
    }
  });
}

/**
 * Updates the floating language toggle button text
 */
function updateToggleButton(lang) {
  const btn = document.getElementById('safesense-lang-toggle');
  if (btn) {
    btn.textContent = lang === 'en' ? TRANSLATIONS['en']['lang_toggle'] : TRANSLATIONS['hi']['lang_toggle'];
  }
}

/**
 * Injects a floating toggle button into the DOM
 */
function injectLanguageToggle() {
  // Only inject if it doesn't already exist
  if (document.getElementById('safesense-lang-toggle')) return;

  const btn = document.createElement('button');
  btn.id = 'safesense-lang-toggle';
  
  const currentLang = getCurrentLanguage();
  btn.textContent = currentLang === 'en' ? TRANSLATIONS['en']['lang_toggle'] : TRANSLATIONS['hi']['lang_toggle'];
  
  // Style the floating glass button
  Object.assign(btn.style, {
    position: 'fixed',
    bottom: '24px',
    right: '24px',
    padding: '10px 20px',
    backgroundColor: 'rgba(0, 0, 0, 0.65)',
    backdropFilter: 'blur(10px)',
    webkitBackdropFilter: 'blur(10px)', // For Safari
    border: '1px solid rgba(255, 255, 255, 0.2)',
    borderRadius: '30px',
    color: '#ffffff',
    fontFamily: 'sans-serif',
    fontWeight: '600',
    fontSize: '14px',
    cursor: 'pointer',
    zIndex: '9999',
    boxShadow: '0 8px 32px 0 rgba(0, 0, 0, 0.3)',
    transition: 'all 0.3s ease'
  });
  
  // Add simple hover effects
  btn.addEventListener('mouseover', () => {
    btn.style.backgroundColor = 'rgba(0, 0, 0, 0.85)';
    btn.style.transform = 'translateY(-2px)';
  });
  btn.addEventListener('mouseout', () => {
    btn.style.backgroundColor = 'rgba(0, 0, 0, 0.65)';
    btn.style.transform = 'translateY(0)';
  });
  
  btn.addEventListener('click', toggleLanguage);
  
  document.body.appendChild(btn);
}

// Auto-apply on page load
document.addEventListener('DOMContentLoaded', () => {
  const currentLang = getCurrentLanguage();
  setLanguage(currentLang);
  injectLanguageToggle();
});
