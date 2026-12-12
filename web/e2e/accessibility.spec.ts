import { expect, test } from "@playwright/test";

test("navigation clavier et actions restent visibles et nommées sur mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 720 });
  const tokenResponse = await page.request.get(
    "http://127.0.0.1:8000/__e2e/launch-token?scenario=default",
  );
  expect(tokenResponse.status()).toBe(200);
  const payload: unknown = await tokenResponse.json();
  const token = (payload as { token: string }).token;

  await page.goto(`/#launch=${encodeURIComponent(token)}`);
  await expect(page.getByRole("heading", { name: "Vos espaces" })).toBeVisible();

  const logoutButton = page.getByRole("button", { name: "Déconnexion" });
  const themeButton = page.getByRole("button", { name: "Mode sombre" });
  await expect(logoutButton).toBeVisible();
  await expect(logoutButton.locator("svg")).toBeVisible();
  await expect(themeButton).toBeVisible();
  await expect(themeButton.locator("svg")).toBeVisible();

  const hasHorizontalOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
  );
  expect(hasHorizontalOverflow).toBe(false);

  await page.keyboard.press("Tab");
  const skipLink = page.getByRole("link", { name: "Aller au contenu principal" });
  await expect(skipLink).toBeFocused();
  await expect(skipLink).toHaveCSS("outline-style", "solid");
  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();
});
