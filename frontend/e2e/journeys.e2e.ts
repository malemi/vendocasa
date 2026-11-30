/**
 * The user's journeys through the built frontend, in order, in one browser:
 * sign-in with an emailed link, a valuation, the approximate-location warning,
 * the re-upload of an expired attachment, the history limit, keyboard use of
 * the chat panel, the ledger's record of every call, sign-out, links that are
 * not valid any more, and what the page loaded along the way.
 */

import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import {
  API_URL,
  APP_URL,
  MICRO_USD_PER_CALL,
  OWNER_EMAIL,
  SESSION_KEY,
  api,
  requestLink,
  signIn,
  signInLinkFor,
  type TestSession,
} from "./stack";

test.describe.configure({ mode: "serial" });

const userEmail = `utente-${Date.now()}@vendocasa.test`;
const PANEL = '[aria-label="VendoCasa — Chat"]';
// A one-page PDF, enough for the upload checks.
const MINIMAL_PDF =
  "%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n" +
  "3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n";

let context: BrowserContext;
let page: Page;
let ownerToken: string;
let usedLink: string;
let signedOut: TestSession | null = null;
let modelCalls = 0;
const requestedOrigins = new Set<string>();

test.beforeAll(async ({ browser }) => {
  // Paid calls are off by default; the owner turns them on through the owner route.
  ownerToken = (await signIn(OWNER_EMAIL)).token;
  const switched = await api("/api/admin/paid-calls", ownerToken, {
    method: "PUT",
    body: JSON.stringify({ enabled: true }),
  });
  expect(switched.status).toBe(200);
  context = await browser.newContext();
  page = await context.newPage();
  page.on("request", (request) => {
    const { protocol, origin } = new URL(request.url());
    if (protocol.startsWith("http")) requestedOrigins.add(origin);
  });
});

test.afterAll(async () => {
  await context?.close();
});

/** Sends a message and waits until its answer has finished streaming. */
async function send(text: string, calls: number) {
  const box = page.locator(`${PANEL} textarea`);
  await box.fill(text);
  await box.press("Enter");
  await expect(page.getByTitle("Ferma")).toHaveCount(0, { timeout: 30_000 });
  await expect(page.getByTitle("Invia")).toBeVisible();
  modelCalls += calls;
}

async function focusIsInsidePanel(): Promise<boolean> {
  return page.evaluate((selector) => document.activeElement?.closest(selector) != null, PANEL);
}

test("a new address signs in with the emailed link and reaches the chat", async () => {
  await page.goto("/");
  await page.getByRole("button", { name: "Valuta ora" }).first().click();
  await page.getByRole("button", { name: "Accetto" }).click();
  await page.getByLabel("Email").fill(userEmail);
  await page.getByRole("button", { name: "Inviami il link" }).click();
  await expect(page.getByText("Ti abbiamo inviato un link a")).toBeVisible();

  // The site is already open in this tab, so only the URL's fragment changes.
  usedLink = await signInLinkFor(userEmail);
  await page.goto(usedLink);
  await expect(page.getByText("Ciao! Sono il tuo consulente")).toBeVisible();
  await expect(page.getByRole("button", { name: "Esci" })).toBeVisible();
  // The link's token does not stay in the address bar.
  expect(new URL(page.url()).hash).toBe("");
});

test("a valuation shows the zone's quotations and reports its comparable sales", async () => {
  await send("Valuta Via Roma 10, Milano, 80 mq", 2);
  await expect(page.getByText("MILANO - Zona B01")).toBeVisible();
  await expect(page.getByText("Semestre: 2024_S2")).toBeVisible();
  await expect(page.getByText("Stima base:")).toBeVisible();
  // The answer is built from the tool result, so these come from the database.
  await expect(page.getByText(/Quotazione OMI NORMALE: 2100(\.0+)?-2800(\.0+)? EUR\/m2/).first()).toBeVisible();
  await expect(page.getByText(/Compravendite comparabili: 3\./).first()).toBeVisible();
  await expect(page.getByText(/232500(\.0+)? EUR/).first()).toBeVisible();
  // An exact location carries no warning.
  await expect(page.getByRole("note")).toHaveCount(0);
});

test("an approximate location is flagged in Italian", async () => {
  await send("Valuta Via Incerta, Milano, 80 mq", 2);
  const note = page.getByRole("note");
  await expect(note).toHaveCount(1);
  await expect(note).toContainText("Posizione approssimativa: verifica che l'indirizzo sia corretto.");
  await expect(note).toContainText("Indirizzo trovato: Milano.");
});

test("an attachment that expired on the server is uploaded again and sent", async () => {
  const uploads: string[] = [];
  page.on("request", (request) => {
    if (request.url() === `${API_URL}/api/documents/upload` && request.method() === "POST") {
      uploads.push(request.method());
    }
  });
  await page.locator(`${PANEL} input[type="file"]`).setInputFiles({
    name: "visura.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from(MINIMAL_PDF),
  });
  await expect(page.getByText("visura.pdf")).toBeVisible();
  // The journey server expires uploads after 4 seconds.
  await page.waitForTimeout(6_000);
  await send("Analizza la visura.", 1);
  await expect(page.getByText("Allegati ricevuti: 1.")).toBeVisible();
  await expect(page.getByText("Un documento allegato è scaduto")).toHaveCount(0);
  expect(uploads).toEqual(["POST", "POST"]);
});

test("at the history limit the chat offers a new conversation, which starts clean", async () => {
  const banner = page.getByText("La conversazione ha raggiunto la lunghezza massima.");
  for (let turn = 0; turn < 30 && !(await banner.isVisible()); turn++) {
    await send(`Domanda ${turn}`, 1);
  }
  await expect(banner).toBeVisible();
  await expect(page.getByTitle("Invia")).toBeDisabled();
  await expect(page.locator(`${PANEL} button[title="Allega PDF o foto"]`)).toBeDisabled();

  await page.getByRole("button", { name: "Nuova conversazione" }).click();
  await expect(banner).toHaveCount(0);
  await expect(page.getByText("Risposta di prova.")).toHaveCount(0);
  await send("Domanda dopo la nuova conversazione", 1);
  await expect(page.getByText("Risposta di prova.")).toHaveCount(1);
});

test("the open panel keeps keyboard focus and returns it; the closed panel is unreachable", async () => {
  await page.keyboard.press("Escape");
  await expect(page.locator(PANEL)).toHaveAttribute("inert", "");

  // Closed: Tab never reaches a control inside the panel.
  await page.locator("body").focus();
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press("Tab");
    expect(await focusIsInsidePanel()).toBe(false);
  }

  // Opened from the keyboard: focus moves in and stays in, both directions.
  const opener = page.getByRole("button", { name: "Valuta ora" }).first();
  await opener.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(PANEL)).not.toHaveAttribute("inert", "");
  expect(await focusIsInsidePanel()).toBe(true);
  for (const key of ["Tab", "Shift+Tab"]) {
    for (let i = 0; i < 15; i++) {
      await page.keyboard.press(key);
      expect(await focusIsInsidePanel()).toBe(true);
    }
  }

  // Escape closes it, and focus goes back to the button that opened it.
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
  await opener.click();
});

test("the ledger charged every model call of this account once, and settled all of them", async () => {
  const userId = await page.evaluate(
    (key) => (JSON.parse(localStorage.getItem(key) as string) as TestSession).account.id,
    SESSION_KEY,
  );
  const report = await api("/api/admin/spending", ownerToken);
  expect(report.status).toBe(200);
  const { accounts, paid_calls_enabled } = (await report.json()) as {
    paid_calls_enabled: boolean;
    accounts: Array<{ account_id: string; spent_usd: number; reserved_usd: number }>;
  };
  expect(paid_calls_enabled).toBe(true);
  const mine = accounts.find((a) => a.account_id === userId);
  expect(mine).toBeDefined();
  expect(mine!.reserved_usd).toBe(0);
  expect(Math.round(mine!.spent_usd * 1_000_000)).toBe(modelCalls * MICRO_USD_PER_CALL);
});

test("signing out ends the session here and on the server", async () => {
  signedOut = await page.evaluate((key) => JSON.parse(localStorage.getItem(key) as string) as TestSession, SESSION_KEY);
  expect((await api("/api/semesters", signedOut.token)).status).toBe(200);
  const ended = page.waitForResponse((response) => response.url() === `${API_URL}/api/auth/sign-out`);
  await page.getByRole("button", { name: "Esci" }).click();
  await expect(page.getByRole("heading", { name: "Accedi a VendoCasa" })).toBeVisible();
  expect((await ended).status()).toBe(204);
  expect(await page.evaluate((key) => localStorage.getItem(key), SESSION_KEY)).toBeNull();
  // Without the session, a protected route refuses the browser.
  const refused = await page.evaluate(async (url) => (await fetch(`${url}/api/transactions`)).status, API_URL);
  expect(refused).toBe(401);
  // The token it had is refused too, wherever it is replayed from.
  const replayed = await api("/api/semesters", signedOut.token);
  expect(replayed.status).toBe(401);
  expect(((await replayed.json()) as { detail: { error: string } }).detail.error).toBe("invalid_token");
});

test("a used or altered link explains itself and offers a new one", async () => {
  const altered = usedLink.slice(0, -1) + (usedLink.endsWith("A") ? "B" : "A");
  // First in this same tab, which signed in with that very link, then in fresh pages.
  for (const [link, fresh] of [[usedLink, false], [usedLink, true], [altered, true]] as const) {
    if (fresh) await page.goto("about:blank");
    await page.goto(link);
    await expect(page.getByText("Questo link non è più valido. Chiedine uno nuovo.")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Accedi a VendoCasa" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Inviami il link" })).toBeVisible();
    expect(new URL(page.url()).hash).toBe("");
    expect(await page.evaluate((key) => localStorage.getItem(key), SESSION_KEY)).toBeNull();
  }
});

test("a link that could not be exchanged works when it is opened again, and is used once", async () => {
  const address = `secondo-${Date.now()}@vendocasa.test`;
  await requestLink(address);
  const link = await signInLinkFor(address);
  const exchanges: number[] = [];
  page.on("response", (response) => {
    if (response.url() === `${API_URL}/api/auth/verify`) exchanges.push(response.status());
  });

  await page.route("**/api/auth/verify", (route) => route.abort());
  await page.goto("about:blank");
  await page.goto(link);
  await expect(page.getByText("Impossibile raggiungere VendoCasa.")).toBeVisible();
  await page.unroute("**/api/auth/verify");

  await page.goto(link);
  await expect(page.getByText("Ciao! Sono il tuo consulente")).toBeVisible();

  // Leaving the home page and coming back does not exchange the link again.
  await page.keyboard.press("Escape");
  await page.getByRole("link", { name: "Privacy" }).first().click();
  await expect(page.getByRole("heading", { name: "Informativa Privacy" })).toBeVisible();
  await page.getByRole("link", { name: "Torna a VendoCasa" }).first().click();
  await expect(page.getByRole("button", { name: "Valuta ora" }).first()).toBeVisible();
  await page.getByRole("button", { name: "Valuta ora" }).first().click();
  await expect(page.getByRole("button", { name: "Esci" })).toBeVisible();
  expect(exchanges).toEqual([200]);
});

test("another account's link, opened in a signed-in tab, starts that account's own conversation", async () => {
  await send("Domanda del secondo", 1);
  await expect(page.getByText("Risposta di prova.")).toHaveCount(1);
  const address = `terzo-${Date.now()}@vendocasa.test`;
  await requestLink(address);
  await page.goto(await signInLinkFor(address));
  await expect
    .poll(() => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? "{}").account?.email, SESSION_KEY))
    .toBe(address);
  await expect(page.getByText("Ciao! Sono il tuo consulente")).toBeVisible();
  await expect(page.getByText("Domanda del secondo")).toHaveCount(0);
  await expect(page.getByText("Risposta di prova.")).toHaveCount(0);
});

test("the legal pages name this server, and no page loads anything from another origin", async () => {
  await page.goto("/privacy");
  await expect(page.getByText("Scaleway:")).toBeVisible();
  await page.goto("/terms");
  await expect(page.getByRole("link", { name: "Informativa Privacy" }).first()).toBeVisible();
  await page.goto("/");
  await page.evaluate(() => document.fonts.ready);
  const loaded = await page.evaluate(() =>
    [...document.fonts].filter((font) => font.status === "loaded").map((font) => font.family.replaceAll('"', "")),
  );
  expect(loaded).toContain("IBM Plex Sans");
  expect([...requestedOrigins].sort()).toEqual([...new Set([new URL(APP_URL).origin, new URL(API_URL).origin])].sort());
});
