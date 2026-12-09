const STAFF_TOKEN_KEY = 'cwa_staff_token';
const TIMEOUT_MS = 8000;

export function getStaffToken() {
  return sessionStorage.getItem(STAFF_TOKEN_KEY) || '';
}

export function setStaffToken(token) {
  if (token) {
    sessionStorage.setItem(STAFF_TOKEN_KEY, token);
  } else {
    sessionStorage.removeItem(STAFF_TOKEN_KEY);
  }
}

export class ApiError extends Error {
  constructor(message, { status = 0, isNetwork = false } = {}) {
    super(message);
    this.status = status;
    this.isNetwork = isNetwork;
  }
}

export async function apiRequest(url, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);

  const headers = {
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers || {}),
  };

  if (options.auth) {
    const token = getStaffToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  try {
    const res = await fetch(url, { ...options, headers, signal: controller.signal });
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = text;
    }

    if (!res.ok) {
      if (res.status === 401 && options.auth) setStaffToken('');
      const msg =
        data && typeof data === 'object' && data.error
          ? data.error
          : `Request failed (${res.status})`;
      throw new ApiError(msg, { status: res.status, isNetwork: false });
    }
    return data;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err.name === 'AbortError') {
      throw new ApiError('Request timed out after 8 seconds.', { isNetwork: true });
    }
    throw new ApiError('Cannot reach the server. Check that it is running.', { isNetwork: true });
  } finally {
    clearTimeout(timer);
  }
}
