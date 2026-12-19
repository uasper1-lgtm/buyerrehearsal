const data = JSON.parse(document.getElementById('account-data')?.textContent || '{}');
const form = document.getElementById('reset-form');
const error = document.getElementById('reset-error');

async function reset(event) {
  event.preventDefault();
  if (!data.uid || !data.token) return;
  const password = form.password.value;
  const password2 = form.password2.value;
  if (password !== password2) {
    error.textContent = data.labels?.mismatch || 'Passwords do not match.';
    return;
  }
  const csrf = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1] || '';
  const response = await fetch('/api/reset_password', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf, 'X-Lang': data.lang || 'en' },
    body: JSON.stringify({ uid: data.uid, token: data.token, password, password2 })
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    error.textContent = result.error || 'The link is invalid or expired.';
    return;
  }
  form.innerHTML = `<p class="account-message verified">${result.message || 'Password updated.'}</p><p><a class="primary link-button" href="/">Continue</a></p>`;
}

if (form) {
  form.addEventListener('submit', reset);
  form.password.focus();
}