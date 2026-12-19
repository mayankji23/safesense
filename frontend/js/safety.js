/**
 * SafeSense AI - Women Safety Mode Controller
 */

// Global variables
const SAFETY_API = (typeof API_BASE_URL !== 'undefined') ? API_BASE_URL : '/api';
let currentLocation = null;
let emergencyContacts = [];
let audioContext = null;
let analyser = null;
let microphone = null;
let isMonitoringAudio = false;

// DOM Elements
const sosBtn = document.getElementById('sos-btn');
const gpsStatus = document.getElementById('gps-status');
const mapsLink = document.getElementById('maps-link');
const alertStatus = document.getElementById('alert-status');
const audioStatus = document.getElementById('audio-status');
const audioLevelBar = document.getElementById('audio-level-bar');
const toggleAudioBtn = document.getElementById('toggle-audio-btn');

const contactNameInput = document.getElementById('contact-name');
const contactPhoneInput = document.getElementById('contact-phone');
const addContactBtn = document.getElementById('add-contact-btn');
const contactsList = document.getElementById('contacts-list');

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    initGPS();
    loadContacts();
    setupEventListeners();
    initShakeDetection();
});

function setupEventListeners() {
    sosBtn.addEventListener('click', () => triggerSOS('button'));
    
    addContactBtn.addEventListener('click', addContact);
    
    toggleAudioBtn.addEventListener('click', () => {
        if (isMonitoringAudio) {
            stopAudioMonitoring();
        } else {
            startAudioMonitoring();
        }
    });
}

// ==========================================
// 1. GPS Tracking
// ==========================================
function initGPS() {
    if ('geolocation' in navigator) {
        navigator.geolocation.watchPosition(
            (position) => {
                currentLocation = {
                    lat: position.coords.latitude,
                    lng: position.coords.longitude
                };
                
                // Update UI
                gpsStatus.textContent = `${currentLocation.lat.toFixed(4)}, ${currentLocation.lng.toFixed(4)}`;
                mapsLink.href = `https://maps.google.com/?q=${currentLocation.lat},${currentLocation.lng}`;
                mapsLink.style.display = 'inline-block';
            },
            (error) => {
                console.error('Error getting location:', error);
                gpsStatus.textContent = 'Location unavailable';
                gpsStatus.style.color = '#ef4444';
            },
            { enableHighAccuracy: true }
        );
    } else {
        gpsStatus.textContent = 'Geolocation not supported';
        gpsStatus.style.color = '#ef4444';
    }
}

// ==========================================
// 2. SOS Trigger Logic
// ==========================================
let isSosActive = false;

function triggerSOS(triggerType = 'button') {
    if (isSosActive) return;
    
    isSosActive = true;
    
    // Update Button UI — neutral "sending" state until the server responds
    sosBtn.classList.add('active');
    sosBtn.innerHTML = 'SOS<br>···';

    // Update Alert Status
    alertStatus.textContent = 'Sending SOS… (' + triggerType + ')';
    alertStatus.style.color = '#f59e0b';
    
    // Prepare payload
    const payload = {
        contacts: emergencyContacts,
        location: currentLocation,
        timestamp: new Date().toISOString(),
        trigger_type: triggerType
    };
    
    // Send API Request — toast reflects what the server ACTUALLY did
    fetch(`${API_BASE_URL}/safety/sos`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            ...authHeaders()
        },
        body: JSON.stringify(payload)
    })
    .then(res => res.json())
    .then(data => {
        const r = data.sms_result || {};
        const provider = data.provider || 'simulated';
        if ((r.sent || 0) > 0) {
            showToast(`SOS sent via ${provider} to ${r.sent} contact(s).`, 'success');
            sosBtn.innerHTML = 'SOS<br>SENT';
            alertStatus.textContent = `SOS delivered via ${provider} (${triggerType})`;
            alertStatus.style.color = '#22c55e';
        } else if ((r.simulated || 0) > 0) {
            showToast('SOS simulated (demo mode) — no SMS provider connected. Check terminal log.', 'warning');
            sosBtn.innerHTML = 'SOS<br>SIMULATED';
            alertStatus.textContent = 'SOS simulated — no SMS provider connected';
            alertStatus.style.color = '#f59e0b';
        } else if ((r.failed || 0) > 0) {
            const err = (r.details && r.details[0] && r.details[0].error) || 'unknown error';
            showToast(`SOS failed: ${err}`, 'danger');
            sosBtn.innerHTML = 'SOS<br>FAILED';
            alertStatus.textContent = 'SOS failed to send';
            alertStatus.style.color = '#ef4444';
        } else {
            showToast(`SOS Alert triggered via ${triggerType}.`, 'info');
        }
    })
    .catch(err => {
        console.error('SOS API Error:', err);
        showToast('SOS request failed — is the backend running?', 'danger');
    });
    
    // Reset after 10 seconds
    setTimeout(() => {
        isSosActive = false;
        sosBtn.classList.remove('active');
        sosBtn.textContent = 'SOS';
        alertStatus.textContent = 'Standing By';
        alertStatus.style.color = '';
    }, 10000);
}

// ==========================================
// 3. Shake Detection
// ==========================================
function initShakeDetection() {
    let lastShakeTime = 0;
    let shakeCount = 0;
    const SHAKE_THRESHOLD = 15;
    const SHAKE_TIMEOUT = 2000; // 2 seconds to get 3 shakes

    if (typeof window.DeviceMotionEvent !== 'undefined') {
        window.addEventListener('devicemotion', (event) => {
            if (!event.acceleration) return;
            
            const x = event.acceleration.x || 0;
            const y = event.acceleration.y || 0;
            const z = event.acceleration.z || 0;
            
            // Calculate total acceleration
            const acceleration = Math.sqrt(x*x + y*y + z*z);
            
            if (acceleration > SHAKE_THRESHOLD) {
                const now = Date.now();
                
                if (now - lastShakeTime > SHAKE_TIMEOUT) {
                    // Reset if too much time passed
                    shakeCount = 0;
                }
                
                shakeCount++;
                lastShakeTime = now;
                
                if (shakeCount >= 3) {
                    shakeCount = 0; // reset
                    triggerSOS('shake');
                    showToast('Shake detected! SOS Alert triggered!');
                }
            }
        });
    } else {
        console.log('DeviceMotionEvent not supported on this device.');
    }
}

// ==========================================
// 4. Audio Monitoring (Scream Detection)
// ==========================================
let consecutiveLoudChecks = 0;
const VOLUME_THRESHOLD = 0.3; // Adjustable threshold (0.0 to 1.0)
let audioInterval = null;

async function startAudioMonitoring() {
    try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
        
        audioContext = new (window.AudioContext || window.webkitAudioContext)();
        analyser = audioContext.createAnalyser();
        analyser.fftSize = 256;
        
        microphone = audioContext.createMediaStreamSource(stream);
        microphone.connect(analyser);
        
        isMonitoringAudio = true;
        audioStatus.textContent = 'Listening...';
        audioStatus.style.color = '#3b82f6';
        toggleAudioBtn.textContent = 'Stop Listening';
        
        const dataArray = new Uint8Array(analyser.frequencyBinCount);
        
        // Monitor volume every 500ms
        audioInterval = setInterval(() => {
            analyser.getByteFrequencyData(dataArray);
            
            // Calculate RMS (Root Mean Square) volume
            let sum = 0;
            for (let i = 0; i < dataArray.length; i++) {
                sum += (dataArray[i] / 255) * (dataArray[i] / 255);
            }
            const rms = Math.sqrt(sum / dataArray.length);
            
            // Update UI bar
            audioLevelBar.style.width = `${Math.min(rms * 100 * 2, 100)}%`;
            if (rms > VOLUME_THRESHOLD) {
                audioLevelBar.style.backgroundColor = '#ef4444';
            } else {
                audioLevelBar.style.backgroundColor = '#3b82f6';
            }
            
            // Trigger logic
            if (rms > VOLUME_THRESHOLD) {
                consecutiveLoudChecks++;
                if (consecutiveLoudChecks >= 2) {
                    consecutiveLoudChecks = 0;
                    triggerSOS('scream_detected');
                }
            } else {
                consecutiveLoudChecks = 0;
            }
            
        }, 500);
        
    } catch (err) {
        console.error('Error accessing microphone:', err);
        showToast('Microphone access denied or unavailable.', 'danger');
        audioStatus.textContent = 'Mic Error';
        audioStatus.style.color = '#ef4444';
    }
}

function stopAudioMonitoring() {
    if (audioInterval) clearInterval(audioInterval);
    if (audioContext && audioContext.state !== 'closed') {
        audioContext.close();
    }
    
    isMonitoringAudio = false;
    audioStatus.textContent = 'Inactive';
    audioStatus.style.color = '';
    audioLevelBar.style.width = '0%';
    audioLevelBar.style.backgroundColor = '#3b82f6';
    
    toggleAudioBtn.textContent = 'Start Listening';
    consecutiveLoudChecks = 0;
}

// ==========================================
// 5. Emergency Contacts Management
// ==========================================
function loadContacts() {
    const saved = localStorage.getItem('safesense_emergency_contacts');
    if (saved) {
        try {
            emergencyContacts = JSON.parse(saved);
        } catch (e) {
            emergencyContacts = [];
        }
    }
    renderContacts();
}

function saveContacts() {
    localStorage.setItem('safesense_emergency_contacts', JSON.stringify(emergencyContacts));
}

function addContact() {
    const name = contactNameInput.value.trim();
    const phone = contactPhoneInput.value.trim();
    
    if (!name || !phone) {
        showToast('Please enter both name and phone number', 'danger');
        return;
    }
    
    emergencyContacts.push({
        id: Date.now().toString(),
        name,
        phone
    });
    
    saveContacts();
    renderContacts();
    
    contactNameInput.value = '';
    contactPhoneInput.value = '';
    showToast('Contact added successfully');
}

function deleteContact(id) {
    emergencyContacts = emergencyContacts.filter(c => c.id !== id);
    saveContacts();
    renderContacts();
}

function renderContacts() {
    contactsList.innerHTML = '';
    
    if (emergencyContacts.length === 0) {
        contactsList.innerHTML = '<p style="color: #a1a1aa; text-align: center;">No emergency contacts added yet.</p>';
        return;
    }
    
    emergencyContacts.forEach(contact => {
        const card = document.createElement('div');
        card.className = 'contact-card glass-interactive';
        
        card.innerHTML = `
            <div class="contact-info">
                <h4>${contact.name}</h4>
                <p>${contact.phone}</p>
            </div>
            <button class="btn btn-danger" onclick="deleteContact('${contact.id}')" style="padding: 5px 10px; font-size: 0.9rem;">Delete</button>
        `;
        
        contactsList.appendChild(card);
    });
    
    // Attach delete handlers globally
    window.deleteContact = deleteContact;
}
