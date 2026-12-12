import { randomBytes } from "node:crypto";
import { defineConfig } from "@playwright/test";

const launchToken = randomBytes(32).toString("base64url");
// Le worker Playwright hérite de l'environnement du processus runner.
process.env.SENSORIQ_E2E_LAUNCH_TOKEN = launchToken;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:8000",
    browserName: "chromium",
    locale: "fr-FR",
    headless: true,
    trace: "retain-on-failure",
  },
  webServer: {
    command: "uv run python scripts/e2e_server.py",
    cwd: "..",
    url: "http://127.0.0.1:8000/health",
    // Un jeton aléatoire implique un serveur neuf pour chaque exécution.
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      ...process.env,
      SENSORIQ_E2E_LAUNCH_TOKEN: launchToken,
    },
  },
});
