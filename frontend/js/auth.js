// Authentication Client Handler
document.addEventListener('DOMContentLoaded', () => {
  const loginForm = document.getElementById('login-form');
  const signupForm = document.getElementById('signup-form');
  const toggleAuth = document.getElementById('toggle-auth-mode');

  if (toggleAuth) {
    toggleAuth.addEventListener('click', (e) => {
      e.preventDefault();
      const isLoginVisible = !loginForm.classList.contains('hidden');
      if (isLoginVisible) {
        loginForm.classList.add('hidden');
        signupForm.classList.remove('hidden');
        document.getElementById('auth-title').innerText = 'Create Account';
        toggleAuth.innerText = 'Already have an account? Log In';
      } else {
        signupForm.classList.add('hidden');
        loginForm.classList.remove('hidden');
        document.getElementById('auth-title').innerText = 'Welcome Back';
        toggleAuth.innerText = "Don't have an account? Sign Up";
      }
    });
  }

  if (loginForm) {
    loginForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const email = document.getElementById('login-email').value;
      const password = document.getElementById('login-password').value;

      try {
        const response = await fetch(`${API_BASE_URL}/auth/login`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email, password })
        });

        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Login failed');

        localStorage.setItem('safesense_token', data.access_token);
        localStorage.setItem('safesense_user', JSON.stringify(data.user));

        showToast(`Welcome back, ${data.user.name}!`, 'success');
        setTimeout(() => window.location.href = 'dashboard.html', 1000);
      } catch (err) {
        showToast(err.message, 'danger');
      }
    });
  }

  if (signupForm) {
    signupForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const name = document.getElementById('signup-name').value;
      const email = document.getElementById('signup-email').value;
      const password = document.getElementById('signup-password').value;

      try {
        const response = await fetch(`${API_BASE_URL}/auth/signup`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name, email, password, role: 'user' })
        });

        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Registration failed');

        localStorage.setItem('safesense_token', data.access_token);
        localStorage.setItem('safesense_user', JSON.stringify(data.user));

        showToast('Account created successfully!', 'success');
        setTimeout(() => window.location.href = 'dashboard.html', 1000);
      } catch (err) {
        showToast(err.message, 'danger');
      }
    });
  }
});
