import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  STORAGE_KEY,
  accessToken,
  currentSession,
  linkTokenFrom,
  requestLink,
  signOut,
  subscribe,
  takeLinkToken,
  verifyLink,
} from "./session";
import { ApiError, errorMessage, NETWORK_ERROR } from "../api/refusals";

const TOKEN = "s".repeat(43);
const ACCOUNT = { id: "id-1", email: "mario@example.com" };

class MemoryStorage {
  private values = new Map<string, string>();
  getItem = (key: string) => this.values.get(key) ?? null;
  setItem = (key: string, value: string) => void this.values.set(key, value);
  removeItem = (key: string) => void this.values.delete(key);
}

const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();
const storageListeners = new Set<(event: { key: string | null }) => void>();
const location = { hash: "", pathname: "/", search: "" };
const replaceState = vi.fn();

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status });
}

function keep() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify({ token: TOKEN, account: ACCOUNT }));
}

beforeEach(() => {
  fetchMock.mockReset();
  replaceState.mockReset();
  Object.assign(location, { hash: "", pathname: "/", search: "" });
  vi.stubGlobal("localStorage", new MemoryStorage());
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("window", {
    location,
    history: { replaceState },
    addEventListener: (_: string, l: (event: { key: string | null }) => void) => storageListeners.add(l),
    removeEventListener: (_: string, l: (event: { key: string | null }) => void) => storageListeners.delete(l),
  });
});

afterEach(() => vi.unstubAllGlobals());

describe("the sign-in link", () => {
  it("is read from the fragment once, and removed from the address bar", () => {
    Object.assign(location, { hash: `#accesso=${TOKEN}`, pathname: "/", search: "?x=1" });
    expect(takeLinkToken()).toBe(TOKEN);
    expect(replaceState).toHaveBeenCalledWith(null, "", "/?x=1");
  });

  it("ignores other fragments and leaves them in place", () => {
    for (const hash of ["", "#", "#come-funziona", "#accesso=", "#altro=1"]) {
      location.hash = hash;
      expect(linkTokenFrom(hash)).toBeNull();
      expect(takeLinkToken()).toBeNull();
    }
    expect(replaceState).not.toHaveBeenCalled();
  });

  it("is exchanged for a session that is kept and announced", async () => {
    fetchMock.mockResolvedValue(json(200, { token: TOKEN, account: ACCOUNT }));
    const seen = vi.fn();
    const stop = subscribe(seen);
    const session = await verifyLink("link-token");
    stop();
    expect(fetchMock.mock.calls[0][0]).toBe("/api/auth/verify");
    expect(JSON.parse(fetchMock.mock.calls[0][1]?.body as string)).toEqual({ token: "link-token" });
    expect(session).toEqual({ token: TOKEN, account: ACCOUNT });
    expect(currentSession()).toEqual(session);
    expect(seen).toHaveBeenCalledWith(session);
  });

  it("shows the refusal and keeps no session when it is not valid any more", async () => {
    const message = "Questo link non è più valido. Chiedine uno nuovo.";
    fetchMock.mockResolvedValue(json(400, { detail: { error: "invalid_link", message } }));
    const error = await verifyLink("used").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(errorMessage(error)).toBe(message);
    expect(currentSession()).toBeNull();
  });
});

describe("asking for a link", () => {
  it("sends the address and no credential", async () => {
    keep();
    fetchMock.mockResolvedValue(json(202, { status: "sent" }));
    await requestLink("mario@example.com");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/auth/link");
    expect(JSON.parse(init?.body as string)).toEqual({ email: "mario@example.com" });
    expect(new Headers(init?.headers).has("authorization")).toBe(false);
  });

  it.each([
    [403, "disposable_email", "Questo indirizzo email non è accettato. Usa un indirizzo personale."],
    [429, "sign_in_limited", "Troppe richieste di accesso. Riprova tra qualche minuto."],
    [400, "invalid_email", "Controlla l'indirizzo email e riprova."],
    [503, "sign_in_email_failed", "Non è stato possibile inviare il link. Riprova tra poco."],
  ])("shows the Italian refusal of a %i %s", async (status, code, message) => {
    fetchMock.mockResolvedValue(json(status, { detail: { error: code, message } }));
    const error = await requestLink("x@example.com").catch((e: unknown) => e);
    expect(errorMessage(error)).toBe(message);
  });

  it("reports an unreachable server in Italian", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    expect(errorMessage(await requestLink("x@example.com").catch((e: unknown) => e))).toBe(NETWORK_ERROR);
  });
});

describe("the stored session", () => {
  it("goes with API calls", () => {
    expect(accessToken()).toBeNull();
    keep();
    expect(accessToken()).toBe(TOKEN);
  });

  it.each(["{", "null", "[]", '{"token":1}', '{"token":"","account":{"id":"1","email":"e"}}', '{"token":"x"}'])(
    "is dropped when it is not a session: %s",
    (stored) => {
      localStorage.setItem(STORAGE_KEY, stored);
      expect(currentSession()).toBeNull();
      expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
    },
  );

  it("follows other tabs until the listener is removed", () => {
    const seen = vi.fn();
    const stop = subscribe(seen);
    keep();
    storageListeners.forEach((l) => l({ key: STORAGE_KEY }));
    expect(seen).toHaveBeenLastCalledWith(expect.objectContaining({ token: TOKEN }));
    storageListeners.forEach((l) => l({ key: "cookieConsent" }));
    expect(seen).toHaveBeenCalledTimes(1);
    stop();
    expect(storageListeners.size).toBe(0);
  });
});

describe("signing out", () => {
  it("forgets the session here and ends it on the server", async () => {
    keep();
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    const seen = vi.fn();
    const stop = subscribe(seen);
    await signOut();
    stop();
    expect(seen).toHaveBeenCalledWith(null);
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/auth/sign-out");
    expect(new Headers(init?.headers).get("authorization")).toBe(`Bearer ${TOKEN}`);
  });

  it("forgets the session even when the server cannot be reached", async () => {
    keep();
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    await signOut();
    expect(accessToken()).toBeNull();
  });
});
