// Tiny fetch wrapper: JSON in/out, CSRF header handled for every write.
let csrfToken = null;

async function loadCsrf() {
  const r = await fetch("/api/auth/csrf", { credentials: "same-origin" });
  csrfToken = (await r.json()).csrf_token;
}

export class ApiError extends Error {
  constructor(code, message, status, extra = {}) { super(message); this.code = code; this.status = status; this.extra = extra; }
}

export async function api(path, { method = "GET", body } = {}, retried = false) {
  const write = method !== "GET";
  if (write && !csrfToken) await loadCsrf();
  const isForm = body instanceof FormData;  // multipart: the browser sets the boundary header itself
  const res = await fetch(path, {
    method, credentials: "same-origin",
    headers: { ...(body && !isForm ? { "Content-Type": "application/json" } : {}), ...(write ? { "X-CSRF-Token": csrfToken } : {}) },
    body: body ? (isForm ? body : JSON.stringify(body)) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = data.error || { code: "error", message: "Something went wrong." };
    if (err.code === "csrf_failed" && !retried) { await loadCsrf(); return api(path, { method, body }, true); }
    throw new ApiError(err.code, err.message, res.status, err);
  }
  return data;
}

export async function currentUser() {
  try { return (await api("/api/me")).user; } catch { return null; }
}

export function resetCsrf() { csrfToken = null; }
