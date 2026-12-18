import type { UserRole } from '../i18n';

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ||
  'http://localhost:8000/api/v1';

let authToken: string | null = null;

export function setAuthToken(token: string | null) {
  authToken = token;
}

export function getApiBase(): string {
  return API_BASE;
}

async function fetchWithTimeout(
  url: string,
  options: RequestInit = {},
  timeoutMs = 4000
): Promise<Response> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const headers = new Headers(options.headers);
    if (authToken && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${authToken}`);
    }
    return await fetch(url, { ...options, headers, signal: controller.signal });
  } finally {
    window.clearTimeout(timer);
  }
}

export async function checkBackendHealth(): Promise<boolean> {
  try {
    const res = await fetchWithTimeout(`${API_BASE}/health`, {}, 2500);
    return res.ok;
  } catch {
    return false;
  }
}

export async function demoSwitchRole(role: UserRole): Promise<string | null> {
  try {
    const res = await fetchWithTimeout(
      `${API_BASE}/auth/demo-switch`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ role }),
      },
      4000
    );
    if (!res.ok) return null;
    const data = (await res.json()) as { access_token?: string };
    if (data.access_token) {
      setAuthToken(data.access_token);
      return data.access_token;
    }
    return null;
  } catch {
    return null;
  }
}

export async function apiPostJson<T>(
  path: string,
  body: unknown,
  timeoutMs = 4000
): Promise<T | null> {
  try {
    const res = await fetchWithTimeout(
      `${API_BASE}${path}`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      timeoutMs
    );
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}

export async function apiUploadChallan<T>(file: File, poRef: string): Promise<T | null> {
  try {
    const form = new FormData();
    form.append('file', file);
    form.append('po_ref', poRef);
    const res = await fetchWithTimeout(
      `${API_BASE}/ocr/challans`,
      { method: 'POST', body: form },
      20000
    );
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}
