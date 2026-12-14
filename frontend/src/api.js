export async function api(path, options={}) {
  const response = await fetch('/api'+path, {
    ...options,
    credentials: 'same-origin',
    headers: {...(options.body instanceof FormData?{}:{'Content-Type': 'application/json'}), ...options.headers},
  });
  if(response.status===204) return null;
  const body = await response.json();
  if(!response.ok) {
    const message=Array.isArray(body.detail)?body.detail.map(e=>`${e.loc.at(-1)}: ${e.msg}`).join(' · '):body.detail;
    const error = new Error(message || 'Something went wrong. Please try again.');
    error.status=response.status;
    throw error;
  }
  return body;
}
