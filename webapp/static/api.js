// The dashboard's only way to the server: same-origin JSON with the per-start token from the page.
// The page never holds a grant; it names proposals, actions and targets, and the server holds the rest.

function token() {
  const meta = document.querySelector('meta[name="dashboard-token"]');
  return meta ? meta.content : '';
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    cache: 'no-store',
    credentials: 'same-origin',
    ...options,
    headers: { 'X-Dashboard-Token': token(), ...(options.body ? { 'Content-Type': 'application/json' } : {}) },
  });
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    const error = new Error((data && data.error) || `The server answered ${response.status}.`);
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}

export function get(path) {
  return request(path);
}

export function post(path, body) {
  return request(path, { method: 'POST', body: JSON.stringify(body) });
}
