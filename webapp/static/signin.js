// TRUST-1 (D77): the sign-in page of a dashboard or the hub. It sends the name and the password once, with the
// page's per-run token, and reloads: the server then serves the page itself, with a session cookie the page never
// reads (HttpOnly). Nothing is stored in the browser.

const meta = (name) => (document.querySelector(`meta[name="${name}"]`) || {}).content || '';
const form = document.getElementById('signin-form');
const message = document.getElementById('signin-message');

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = form.querySelector('button');
  message.textContent = '';
  button.disabled = true;
  try {
    const response = await fetch('/api/sign-in', {
      method: 'POST',
      cache: 'no-store',
      credentials: 'same-origin',
      headers: { [meta('signin-header')]: meta('signin-token'), 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: form.elements.name.value.trim(), password: form.elements.password.value }),
    });
    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }
    if (response.ok) {
      window.location.reload();
      return;
    }
    message.textContent = (data && data.error) || `The server answered ${response.status}.`;
  } catch (error) {
    message.textContent = `No answer from Bounded Response: ${error.message}`;
  } finally {
    form.elements.password.value = '';
    button.disabled = false;
  }
});

document.getElementById('signin-name').focus();
