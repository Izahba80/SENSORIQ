import { expect, test } from "@playwright/test";

const launchToken = process.env.SENSORIQ_E2E_LAUNCH_TOKEN;

test("revoking a local session clears protected data in every tab", async ({ context, page }) => {
  expect(launchToken, "Playwright must provide an isolated launch token").toBeTruthy();

  await page.goto(`/#launch=${encodeURIComponent(launchToken ?? "")}`);
  await expect(page.getByRole("heading", { name: "Vos espaces" })).toBeVisible();

  // Le titre est statique : attendre ce bouton prouve que le bootstrap est terminé.
  await expect(page.getByRole("button", { name: "Déconnexion" })).toBeVisible();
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
