import { expect, test } from "@playwright/test";

test("revoking a local session clears protected data in every tab", async ({ context, page }) => {
  const tokenResponse = await page.request.get("http://127.0.0.1:8000/__e2e/launch-token");
  expect(tokenResponse.status()).toBe(200);
  const tokenPayload: unknown = await tokenResponse.json();
  expect(tokenPayload).toMatchObject({ token: expect.any(String) });
  const launchToken = (tokenPayload as { token: string }).token;
  expect(launchToken.length).toBeGreaterThanOrEqual(32);

  const exchangeResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/local/session") &&
      response.request().method() === "POST",
  );
  await page.goto(`/#launch=${encodeURIComponent(launchToken)}`);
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

  // La création directe via l'API ne met pas à jour l'état React déjà chargé.
  // Recharger la page force une nouvelle lecture de la liste avec la session existante.
  await page.reload();
  await expect(page.getByRole("heading", { name: "SEC-01-playwright-session" })).toBeVisible();

  const secondPage = await context.newPage();
  await secondPage.goto("/");
  await expect(
    secondPage.getByRole("heading", { name: "SEC-01-playwright-session" }),
  ).toBeVisible();

  // Un troisième onglet reçoit une réponse authentifiée retardée : il n'a pas
  // encore observé son identifiant de session lorsque le premier onglet se déconnecte.
  let releaseDelayedResponse!: () => void;
  let signalDelayedResponseCaptured!: () => void;
  const delayedResponseGate = new Promise<void>((resolve) => {
    releaseDelayedResponse = resolve;
  });
  const delayedResponseCaptured = new Promise<void>((resolve) => {
    signalDelayedResponseCaptured = resolve;
  });
  const thirdPage = await context.newPage();
  await thirdPage.route("**/api/v1/workspaces", async (route) => {
    const response = await route.fetch();
    const body = await response.body();
    signalDelayedResponseCaptured();
    await delayedResponseGate;
    await route.fulfill({
      status: response.status(),
      headers: response.headers(),
      body,
    });
  });
  const delayedNavigation = thirdPage.goto("/");
  await delayedResponseCaptured;

  // L'onglet initiateur n'a pas encore reçu les en-têtes de sa requête protégée :
  // son identifiant de session est donc inconnu au moment du logout.
  await expect(thirdPage.getByRole("button", { name: "Déconnexion" })).toBeVisible();
  await thirdPage.getByRole("button", { name: "Déconnexion" }).click();

  const closedNotice =
    "La session locale est terminée. Fermez puis relancez SensorIQ pour en ouvrir une nouvelle. Aucune reconnexion automatique ne sera tentée.";
  await expect(page.getByText(closedNotice)).toBeVisible();
  await expect(secondPage.getByText(closedNotice)).toBeVisible();
  await expect(thirdPage.getByText(closedNotice)).toBeVisible();
  await expect(page.getByRole("heading", { name: "SEC-01-playwright-session" })).toHaveCount(0);
  await expect(
    secondPage.getByRole("heading", { name: "SEC-01-playwright-session" }),
  ).toHaveCount(0);

  releaseDelayedResponse();
  await delayedNavigation;
  await expect(thirdPage.getByText(closedNotice)).toBeVisible();
  await expect(
    thirdPage.getByRole("heading", { name: "SEC-01-playwright-session" }),
  ).toHaveCount(0);

  const protectedStatus = await secondPage.evaluate(async () => {
    const response = await fetch("/api/v1/workspaces");
    return response.status;
  });
  expect(protectedStatus).toBe(401);

  await thirdPage.close();
  await secondPage.close();
});


test("an auth.required response from openapi-fetch invalidates the React session", async ({ page }) => {
  const tokenResponse = await page.request.get("http://127.0.0.1:8000/__e2e/launch-token");
  expect(tokenResponse.status()).toBe(200);
  const payload: unknown = await tokenResponse.json();
  const launchToken = (payload as { token: string }).token;

  await page.goto(`/#launch=${encodeURIComponent(launchToken)}`);
  await expect(page.getByRole("heading", { name: "Vos espaces" })).toBeVisible();

  const creationStatus = await page.evaluate(async () => {
    const response = await fetch("/api/v1/workspaces", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: "SEC-01-openapi-fetch-401",
        description: "Donnée protégée pour le test de l'intercepteur",
        retention_policy: {},
        settings: {},
      }),
    });
    return response.status;
  });
  expect(creationStatus).toBe(201);

  await page.reload();
  await expect(page.getByRole("heading", { name: "SEC-01-openapi-fetch-401" })).toBeVisible();

  // Révoquer côté serveur, puis recharger : App effectue son GET via openapi-fetch.
  // La réponse 401 auth.required doit traverser client.ts et invalider l'état React.
  const revocationStatus = await page.evaluate(async () => {
    const response = await fetch("/api/v1/local/session", { method: "DELETE" });
    return response.status;
  });
  expect(revocationStatus).toBe(204);

  const unauthorizedResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/workspaces") &&
      response.request().method() === "GET" &&
      response.status() === 401,
  );
  await page.reload();
  await unauthorizedResponse;

  await expect(page.getByText("La session locale est absente ou expirée. Fermez puis relancez SensorIQ pour ouvrir une nouvelle session.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "SEC-01-openapi-fetch-401" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Déconnexion" })).toHaveCount(0);
});


for (const identityFailure of [
  {
    status: 401,
    code: "auth.identity_invalid",
    title: "Profil local indisponible",
    message:
      "Le profil local est introuvable ou indisponible. Fermez puis relancez SensorIQ ; si le problème persiste, vérifiez le stockage local.",
  },
  {
    status: 403,
    code: "auth.identity_inactive",
    title: "Profil local indisponible",
    message: "Le profil local est désactivé ou verrouillé. Réactivez-le avant d’ouvrir une nouvelle session.",
  },
]) {
  test(`a ${identityFailure.code} response closes the session with a specific notice and no retry loop`, async ({ page }) => {
    const tokenResponse = await page.request.get("http://127.0.0.1:8000/__e2e/launch-token");
    expect(tokenResponse.status()).toBe(200);
    const payload: unknown = await tokenResponse.json();
    const launchToken = (payload as { token: string }).token;
    let workspaceReads = 0;

    await page.route("**/api/v1/workspaces", async (route) => {
      if (route.request().method() === "GET") {
        workspaceReads += 1;
        await route.fulfill({
          status: identityFailure.status,
          contentType: "application/problem+json",
          body: JSON.stringify({
            type: `urn:sensoriq:problem:${identityFailure.code}`,
            title: identityFailure.status === 401 ? "Unauthorized" : "Forbidden",
            status: identityFailure.status,
            code: identityFailure.code,
            parameters: {},
          }),
        });
        return;
      }
      await route.continue();
    });

    await page.goto(`/#launch=${encodeURIComponent(launchToken)}`);

    const alert = page.getByRole("alert");
    await expect(alert.getByText(identityFailure.title, { exact: true })).toBeVisible();
    await expect(alert.getByText(identityFailure.message, { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Réessayer" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Déconnexion" })).toHaveCount(0);
    expect(workspaceReads).toBe(1);
  });
}

test("theme and language preferences persist across a page reload", async ({ page }) => {
  const tokenResponse = await page.request.get("http://127.0.0.1:8000/__e2e/launch-token");
  expect(tokenResponse.status()).toBe(200);
  const payload: unknown = await tokenResponse.json();
  const launchToken = (payload as { token: string }).token;

  await page.goto(`/#launch=${encodeURIComponent(launchToken)}`);
  await expect(page.getByRole("button", { name: "Anglais" })).toBeVisible();
  await page.getByRole("button", { name: "Anglais" }).click();
  await expect(page.getByRole("button", { name: "English" })).toHaveAttribute("aria-pressed", "true");

  await page.getByRole("button", { name: "Dark mode" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");

  await page.reload();

  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("button", { name: "English" })).toHaveAttribute("aria-pressed", "true");
  expect(await page.evaluate(() => localStorage.getItem("sensoriq.theme"))).toBe("dark");
  expect(await page.evaluate(() => localStorage.getItem("sensoriq.language"))).toBe("en");
});

test("a failed sign-out shows a sign-out error and keeps the session available", async ({ page }) => {
  const tokenResponse = await page.request.get("http://127.0.0.1:8000/__e2e/launch-token");
  expect(tokenResponse.status()).toBe(200);
  const payload: unknown = await tokenResponse.json();
  const launchToken = (payload as { token: string }).token;

  await page.goto(`/#launch=${encodeURIComponent(launchToken)}`);
  await expect(page.getByRole("heading", { name: "Vos espaces" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Déconnexion" })).toBeVisible();

  await page.route("**/api/v1/local/session", async (route) => {
    if (route.request().method() === "DELETE") {
      await route.fulfill({ status: 503, contentType: "application/json", body: "{}" });
      return;
    }
    await route.continue();
  });

  await page.getByRole("button", { name: "Déconnexion" }).click();

  const alert = page.getByRole("alert");
  await expect(alert.getByText("Déconnexion impossible", { exact: true })).toBeVisible();
  await expect(alert.getByText("La session n’a pas pu être fermée. Réessayez.", { exact: true })).toBeVisible();
  await expect(alert.getByText("Impossible de charger les espaces", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Déconnexion" })).toBeVisible();
  await expect(page.locator("#workspaces .workspace-results")).toHaveAttribute("aria-busy", "false");
});


test("a failed launch-token exchange shows a session-specific error and ends loading", async ({ page }) => {
  const tokenResponse = await page.request.get("http://127.0.0.1:8000/__e2e/launch-token");
  expect(tokenResponse.status()).toBe(200);
  const payload: unknown = await tokenResponse.json();
  const launchToken = (payload as { token: string }).token;

  await page.route("**/api/v1/local/session", async (route) => {
    if (route.request().method() === "POST") {
      await route.fulfill({ status: 503, contentType: "application/json", body: "{}" });
      return;
    }
    await route.continue();
  });

  await page.goto(`/#launch=${encodeURIComponent(launchToken)}`);

  const alert = page.getByRole("alert");
  await expect(alert.getByText("Ouverture de session impossible", { exact: true })).toBeVisible();
  await expect(alert.getByText("La session locale n’a pas pu être ouverte. Redémarrez SensorIQ.", { exact: true })).toBeVisible();
  await expect(page.locator(".spinner")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Déconnexion" })).toHaveCount(0);
});

test("a workspace API failure can be retried without reopening the session", async ({ page }) => {
  const tokenResponse = await page.request.get("http://127.0.0.1:8000/__e2e/launch-token");
  expect(tokenResponse.status()).toBe(200);
  const payload: unknown = await tokenResponse.json();
  const launchToken = (payload as { token: string }).token;
  let workspaceReads = 0;

  await page.route("**/api/v1/workspaces", async (route) => {
    if (route.request().method() === "GET" && workspaceReads++ === 0) {
      await route.fulfill({ status: 503, contentType: "application/json", body: "{}" });
      return;
    }
    await route.continue();
  });

  await page.goto(`/#launch=${encodeURIComponent(launchToken)}`);

  const alert = page.getByRole("alert");
  await expect(alert.getByText("Impossible de charger les espaces", { exact: true })).toBeVisible();
  await expect(alert.getByText("Vérifiez que SensorIQ fonctionne, puis réessayez.", { exact: true })).toBeVisible();
  await expect(page.locator("#workspaces .workspace-results")).toHaveAttribute("aria-busy", "false");
  await expect(page.locator(".spinner")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Déconnexion" })).toBeVisible();

  await page.getByRole("button", { name: "Réessayer" }).click();
  await expect(page.locator("#workspaces .workspace-results")).toHaveAttribute("aria-busy", "false");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(
    page.locator("#workspaces .workspace-results .workspace-list, #workspaces .workspace-results .empty-panel"),
  ).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Déconnexion" })).toBeVisible();
  expect(workspaceReads).toBe(2);
});

test("the production CSP permits the local SPA without browser violations", async ({ page }) => {
  await page.addInitScript(() => {
    const violations: string[] = [];
    document.addEventListener("securitypolicyviolation", (event) => {
      violations.push(`${event.violatedDirective}: ${event.blockedURI}`);
    });
    Object.defineProperty(window, "__sensoriqCspViolations", {
      value: violations,
      configurable: false,
    });
  });

  const response = await page.goto("/");
  expect(response?.status()).toBe(200);
  expect(response?.headers()["content-security-policy"]).toContain("default-src 'self'");

  await expect(page.getByRole("heading", { name: "Vos espaces" })).toBeVisible();
  await page.getByRole("button", { name: "Mode sombre" }).click();
  await page.getByRole("button", { name: "Anglais" }).click();

  const violations = await page.evaluate(() => {
    return (window as Window & { __sensoriqCspViolations: string[] }).__sensoriqCspViolations;
  });
  expect(violations).toEqual([]);
});
