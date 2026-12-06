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
  if (response.status === 401 && data && data.signin) {
    // TRUST-1: the session ended (idle, restarted, removed): the same address serves the sign-in page
    window.location.reload();
  }
  if (!response.ok) {
    const error = new Error((data && data.error) || `The server answered ${response.status}.`);
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}

// DASH-6: a file the server makes (the history's export), saved by the browser; the token goes in the header, never
// in a link.
export async function download(path) {
  const response = await fetch(path, { cache: 'no-store', credentials: 'same-origin', headers: { 'X-Dashboard-Token': token() } });
  if (!response.ok) throw new Error(`The server answered ${response.status}.`);
  const name = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') || '')?.[1] || 'export.jsonl';
  const link = document.createElement('a');
  link.href = URL.createObjectURL(await response.blob());
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

export function get(path) {
  return request(path);
}

export function post(path, body) {
  return request(path, { method: 'POST', body: JSON.stringify(body) });
}
