import { expect, test, type Page } from "@playwright/test";

async function openSession(page: Page, scenario: "idle-expiry" | "absolute-expiry") {
  const tokenResponse = await page.request.get(
    `http://127.0.0.1:8000/__e2e/launch-token?scenario=${scenario}`,
  );
  expect(tokenResponse.status()).toBe(200);
  const payload: unknown = await tokenResponse.json();
  expect(payload).toMatchObject({ token: expect.any(String) });
  const token = (payload as { token: string }).token;

  await page.goto(`/#launch=${encodeURIComponent(token)}`);
  await expect(page.getByRole("heading", { name: "Vos espaces" })).toBeVisible();
  await expect(page.locator(".empty-panel, .workspace-list")).toBeVisible();
}

async function expectSessionExpired(page: Page) {
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByRole("button", { name: "Déconnexion" })).toHaveCount(0);
  const protectedStatus = await page.evaluate(async () => {
    const response = await fetch("/api/v1/workspaces");
    return response.status;
  });
  expect(protectedStatus).toBe(401);
}

test("une session inactive est fermée au retour d'un onglet en arrière-plan", async ({
  page,
}) => {
  // Chromium headless ne garantit pas que deux Page du même contexte changent
  // document.visibilityState. On simule le cycle de visibilité et le throttling
  // du minuteur de session, sans modifier le coordinateur ni le code de production.
  await page.addInitScript(() => {
    const nativeSetTimeout = window.setTimeout.bind(window);
    window.setTimeout = ((handler: TimerHandler, timeout?: number) => {
      if (typeof timeout === "number" && timeout >= 7_000) return 0;
      return nativeSetTimeout(handler, timeout);
    }) as typeof window.setTimeout;
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => document.documentElement?.dataset.e2eVisibility ?? "visible",
    });
  });
  await openSession(page, "idle-expiry");

  await page.evaluate(() => {
    document.documentElement.dataset.e2eVisibility = "hidden";
    document.dispatchEvent(new Event("visibilitychange"));
  });

  // L'inactivité est configurée à 8 s uniquement dans le serveur E2E.
  // Le minuteur client est suspendu pour reproduire un onglet fortement throttlé.
  await page.waitForTimeout(9_000);
  await page.evaluate(() => {
    document.documentElement.dataset.e2eVisibility = "visible";
    document.dispatchEvent(new Event("visibilitychange"));
  });

  await expectSessionExpired(page);
});

test("la durée absolue ferme la session malgré une longue limite d'inactivité", async ({
  page,
}) => {
  test.setTimeout(30_000);
  await openSession(page, "absolute-expiry");

  // La limite absolue est de 8 s et l'inactivité de 60 s dans ce scénario isolé.
  await expect(page.getByRole("alert")).toBeVisible({ timeout: 12_000 });
  await expectSessionExpired(page);
});
