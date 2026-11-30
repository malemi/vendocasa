/**
 * The signed-in session on this device.
 *
 * A sign-in link returns to the site with a single-use token in the URL
 * fragment, which browsers never send to a server. The token is exchanged for
 * a session (POST /api/auth/verify), and the session's token goes with every
 * API call. The session is kept in localStorage, so it survives a reload, and
 * other open tabs follow it through the `storage` event. Only the server knows
 * when a session ends: it renews one in use, and refuses one that is over.
 */

import { apiErrorFromResponse } from "../api/refusals";

const API_BASE = import.meta.env.VITE_API_URL || "";
export const STORAGE_KEY = "vendocasa.session";
const LINK_PARAMETER = "accesso";

export interface Session {
  token: string;
  account: { id: string; email: string };
}

type Listener = (session: Session | null) => void;
const listeners = new Set<Listener>();

function isSession(value: unknown): value is Session {
  if (typeof value !== "object" || value === null) return false;
  const { token, account } = value as Record<string, unknown>;
  if (typeof token !== "string" || !token) return false;
  if (typeof account !== "object" || account === null) return false;
  const { id, email } = account as Record<string, unknown>;
  return typeof id === "string" && typeof email === "string";
}

/** The session stored on this device, or null. */
export function currentSession(): Session | null {
  const stored = localStorage.getItem(STORAGE_KEY);
  if (stored === null) return null;
  let parsed: unknown = null;
  try {
    parsed = JSON.parse(stored);
  } catch {
    parsed = null;
  }
  if (isSession(parsed)) return parsed;
  localStorage.removeItem(STORAGE_KEY);
  return null;
}

/** The token to send with API calls. */
export function accessToken(): string | null {
  return currentSession()?.token ?? null;
}

function store(session: Session | null): void {
  if (session) localStorage.setItem(STORAGE_KEY, JSON.stringify(session));
  else localStorage.removeItem(STORAGE_KEY);
  listeners.forEach((listener) => listener(session));
}

/** Follow this device's session, including changes made by other tabs. */
export function subscribe(listener: Listener): () => void {
  listeners.add(listener);
  const onStorage = (event: StorageEvent) => {
    if (event.key === STORAGE_KEY || event.key === null) listener(currentSession());
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

async function post(path: string, body?: unknown, token?: string): Promise<Response> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["Authorization"] = `Bearer ${token}`;
  return fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

/** Ask for a sign-in link. New addresses register with the same link. */
export async function requestLink(email: string): Promise<void> {
  const response = await post("/api/auth/link", { email });
  if (!response.ok) throw await apiErrorFromResponse(response);
}

/** The link's token from a URL fragment, or null. */
export function linkTokenFrom(hash: string): string | null {
  return new URLSearchParams(hash.replace(/^#/, "")).get(LINK_PARAMETER) || null;
}

/** Read the link's token once, and take it out of the address bar and history. */
export function takeLinkToken(): string | null {
  const token = linkTokenFrom(window.location.hash);
  if (token !== null) {
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }
  return token;
}

/** Exchange a link's token for a session, and keep the session. */
export async function verifyLink(token: string): Promise<Session> {
  const response = await post("/api/auth/verify", { token });
  if (!response.ok) throw await apiErrorFromResponse(response);
  const { token: sessionToken, account } = (await response.json()) as Session;
  const session: Session = { token: sessionToken, account };
  store(session);
  return session;
}

/**
 * Sign out on this device. The session is forgotten here first, whatever
 * happens, and then ended on the server; other devices stay signed in.
 */
export async function signOut(): Promise<void> {
  const token = accessToken();
  store(null);
  if (!token) return;
  try {
    await post("/api/auth/sign-out", undefined, token);
  } catch {
    // The server could not be reached. Nothing here keeps the token any more,
    // and the session ends on its own when it goes unused.
  }
}
