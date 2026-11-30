/**
 * The stack the journeys run against: the development database and mail
 * catcher (docker-compose.yml), the backend from backend/tests/e2e/serve.py
 * and the built frontend.
 *
 * External mode: when E2E_APP_URL is set, the journeys start no servers and
 * drive an already running deployment, such as the server rehearsal
 * (deploy/compose.rehearsal.yaml), where the app and its API share that one
 * origin. E2E_MAILPIT_URL is then the rehearsal's mail catcher.
 */

export const EXTERNAL_APP_URL = process.env.E2E_APP_URL || undefined;
export const API_URL = EXTERNAL_APP_URL ?? "http://127.0.0.1:8000";
export const APP_URL = EXTERNAL_APP_URL ?? "http://127.0.0.1:4173";
export const MAILPIT_URL = process.env.E2E_MAILPIT_URL || "http://127.0.0.1:8025";
export const OWNER_EMAIL = "owner@vendocasa.test";
export const SESSION_KEY = "vendocasa.session";

/** Micro-dollars one substitute model call costs (backend/tests/e2e/substitute.py). */
export const MICRO_USD_PER_CALL = 4_500;

export interface TestSession {
  token: string;
  account: { id: string; email: string };
}

/** The sign-in link in the latest message the mail catcher holds for `email`. */
export async function signInLinkFor(email: string): Promise<string> {
  const query = encodeURIComponent(`to:"${email}"`);
  for (let attempt = 0; attempt < 40; attempt++) {
    const search = await fetch(`${MAILPIT_URL}/api/v1/search?query=${query}`);
    const { messages } = (await search.json()) as { messages: Array<{ ID: string }> };
    if (messages.length > 0) {
      const message = await fetch(`${MAILPIT_URL}/api/v1/message/${messages[0].ID}`);
      const { HTML, Text } = (await message.json()) as { HTML: string; Text: string };
      const href = HTML.match(/href="([^"]*#accesso=[^"]*)"/)?.[1];
      if (!href || !Text.includes(href)) throw new Error(`No sign-in link in the message to ${email}`);
      return href;
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(`No message for ${email} in the mail catcher`);
}

/** Delete every message the mail catcher holds for `email`. */
export async function forgetMessagesTo(email: string): Promise<void> {
  const query = encodeURIComponent(`to:"${email}"`);
  const deleted = await fetch(`${MAILPIT_URL}/api/v1/search?query=${query}`, { method: "DELETE" });
  if (!deleted.ok) throw new Error(`Deleting the messages to ${email}: ${deleted.status}`);
}

/** Ask the backend to email a sign-in link. */
export async function requestLink(email: string): Promise<void> {
  const requested = await fetch(`${API_URL}/api/auth/link`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ email }),
  });
  if (requested.status !== 202) throw new Error(`link for ${email}: ${requested.status}`);
}

/** A session obtained the way a user obtains it: request, email, link. */
export async function signIn(email: string): Promise<TestSession> {
  await forgetMessagesTo(email);
  await requestLink(email);
  const token = new URLSearchParams(new URL(await signInLinkFor(email)).hash.slice(1)).get("accesso");
  const verified = await fetch(`${API_URL}/api/auth/verify`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ token }),
  });
  if (verified.status !== 200) throw new Error(`verify for ${email}: ${verified.status}`);
  return (await verified.json()) as TestSession;
}

export async function api(path: string, token: string, init: RequestInit = {}): Promise<Response> {
  return fetch(`${API_URL}${path}`, {
    ...init,
    headers: { ...(init.headers ?? {}), Authorization: `Bearer ${token}`, "content-type": "application/json" },
  });
}
