/**
 * Browser journeys on the development stack: the built frontend, the real
 * backend over HTTP, PostgreSQL and a mail catcher (docker-compose.yml), with
 * deterministic stand-ins for the model provider and the public geocoders. How
 * to run them: docs/deployment.md, section "Tests".
 *
 * With E2E_APP_URL set (external mode, e2e/stack.ts), no server is started:
 * the journeys drive the deployment already running at that origin.
 */

import { defineConfig, devices } from "@playwright/test";
import { API_URL, APP_URL, EXTERNAL_APP_URL } from "./e2e/stack";

const inherited = Object.fromEntries(
  Object.entries(process.env).filter((entry): entry is [string, string] => entry[1] !== undefined),
);

const localServers = [
  {
    command: ".venv/bin/python -m tests.e2e.serve",
    cwd: "../backend",
    url: `${API_URL}/api/health`,
    env: inherited,
    timeout: 120_000,
    reuseExistingServer: false,
    stdout: "pipe" as const,
  },
  {
    command: "npm run build && npx vite preview --host 127.0.0.1 --port 4173 --strictPort",
    url: APP_URL,
    env: { ...inherited, VITE_API_URL: API_URL },
    timeout: 180_000,
    reuseExistingServer: false,
  },
];

export default defineConfig({
  testDir: "e2e",
  testMatch: "**/*.e2e.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  reporter: [["list"]],
  use: { ...devices["Desktop Chrome"], baseURL: APP_URL, trace: "retain-on-failure" },
  webServer: EXTERNAL_APP_URL ? undefined : localServers,
});
