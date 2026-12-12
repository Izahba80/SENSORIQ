import { expect, test } from "@playwright/test";
import { readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const launchTokenFile = join(tmpdir(), "sensoriq-e2e-launch-token.txt");
const launchToken = readFileSync(launchTokenFile, "utf8");

test.afterAll(() => {
  rmSync(launchTokenFile, { force: true });
});

test("revoking a local session clears protected data in every tab", async ({ context, page }) => {
  expect(launchToken, "Playwright must provide an isolated launch token").toBeTruthy();

  const diagnosticResponse = await page.request.post(
    "http://127.0.0.1:8000/__e2e/diagnostics/launch-token",
    { data: { token: launchToken } },
  );
  expect(diagnosticResponse.status()).toBe(200);
  expect(await diagnosticResponse.json()).toEqual({
    provided_token_matches_server: true,
    manager_token_matches_server: true,
    token_already_consumed: false,
  });

  const exchangeResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/local/session") &&
      response.request().method() === "POST",
  );
  await page.goto(`/#launch=${encodeURIComponent(launchToken ?? "")}`);
  await expect(page.getByRole("heading", { name: "Vos espaces" })).toBeVisible();

  // Synchroniser sur l'échange HTTP réel, pas sur un libellé React dépendant de l'i18n.
  const exchangeResponse = await exchangeResponsePromise;
  expect(
    exchangeResponse.status(),
    "L'échange du jeton de lancement doit répondre 204.",
  ).toBe(204);
  await expect
    .poll(async () =>
      (await context.cookies()).some((cookie) => cookie.name === "sensoriq_launch"),
    )
    .toBe(true);
  const sessionCookie = (await context.cookies()).find(
    (cookie) => cookie.name === "sensoriq_launch",
  );
  expect(sessionCookie).toMatchObject({
    httpOnly: true,
    path: "/api/v1",
    sameSite: "Strict",
  });

  const creation = await page.evaluate(async () => {
    const response = await fetch("/api/v1/workspaces", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: "SEC-01-playwright-session",
        description: "Donnée temporaire du test navigateur",
        retention_policy: {},
        settings: {},
      }),
    });
    return response.status;
  });
  expect(creation).toBe(201);
  await expect(page.getByRole("heading", { name: "SEC-01-playwright-session" })).toBeVisible();

  const secondPage = await context.newPage();
  await secondPage.goto("/");
  await expect(
    secondPage.getByRole("heading", { name: "SEC-01-playwright-session" }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Déconnexion" }).click();

  await expect(page.getByText("Vous êtes déconnecté.")).toBeVisible();
  await expect(secondPage.getByText("Vous êtes déconnecté.")).toBeVisible();
  await expect(
    secondPage.getByRole("heading", { name: "SEC-01-playwright-session" }),
  ).toHaveCount(0);

  const protectedStatus = await secondPage.evaluate(async () => {
    const response = await fetch("/api/v1/workspaces");
    return response.status;
  });
  expect(protectedStatus).toBe(401);

  await secondPage.close();
});
