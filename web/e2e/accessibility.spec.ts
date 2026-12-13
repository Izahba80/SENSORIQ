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

  const workspaceResults = page.locator("#workspaces").getByRole("region", { name: "Vos espaces" });
  await expect(workspaceResults).toHaveAttribute("aria-live", "polite");
  await expect(workspaceResults).toHaveAttribute("aria-busy", "false");
  await expect(workspaceResults.locator(".empty-panel, .workspace-list")).toBeVisible();

  const logoutButton = page.getByRole("button", { name: "Déconnexion" });
  const themeButton = page.getByRole("button", { name: "Mode sombre" });
  const frenchButton = page.getByRole("button", { name: "Français" });
  const englishButton = page.getByRole("button", { name: "Anglais" });
  await expect(frenchButton).toHaveAttribute("aria-pressed", "true");
  await expect(englishButton).toHaveAttribute("aria-pressed", "false");
  await expect(logoutButton).toBeVisible();
  await expect(logoutButton.locator("svg")).toBeVisible();
  await expect(themeButton).toBeVisible();
  await expect(themeButton.locator("svg")).toBeVisible();

  for (const button of [logoutButton, themeButton, frenchButton, englishButton]) {
    const bounds = await button.boundingBox();
    expect(bounds?.width ?? 0).toBeGreaterThanOrEqual(24);
    expect(bounds?.height ?? 0).toBeGreaterThanOrEqual(24);
  }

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

  // Vérifie le parcours clavier inverse depuis le contenu vers les commandes.
  await page.keyboard.press("Shift+Tab");
  await expect(themeButton).toBeFocused();
  await expect(themeButton).toHaveCSS("outline-style", "solid");
  await page.keyboard.press("Shift+Tab");
  await expect(logoutButton).toBeFocused();
  await expect(logoutButton).toHaveCSS("outline-style", "solid");
  await page.keyboard.press("Shift+Tab");
  await expect(englishButton).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(frenchButton).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(page.getByRole("link", { name: "Espaces" })).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(page.getByRole("link", { name: "SensorIQ" })).toBeFocused();

  const workspaceLink = page.getByRole("link", { name: "Espaces" });
  const localModeLabel = page.getByText("Mode local", { exact: true });
  for (const width of [320, 390, 520, 521, 600, 800]) {
    await page.setViewportSize({ width, height: 720 });
    await expect(localModeLabel).toBeAttached();
    await expect(localModeLabel).toHaveCSS("display", "block");
    await expect(localModeLabel).toHaveCSS("position", "absolute");
    await expect(workspaceLink).toHaveAttribute("title", "Espaces");
  }

  for (const width of [320, 390, 520, 521, 600, 800, 801, 1024, 1280]) {
    await page.setViewportSize({ width, height: 720 });
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(hasOverflow, `horizontal overflow at viewport width ${width}px`).toBe(false);
  }

  await englishButton.click();
  const englishLanguageButton = page.getByRole("button", { name: "English" });
  const frenchLanguageButton = page.getByRole("button", { name: "French" });
  await expect(englishLanguageButton).toHaveAttribute("aria-pressed", "true");
  await expect(frenchLanguageButton).toHaveAttribute("aria-pressed", "false");
  await expect(
    page.getByRole("heading", { name: "Workspaces", level: 1, exact: true }),
  ).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("link", { name: "Workspaces" })).toHaveAttribute(
    "title",
    "Workspaces",
  );

  await page.locator(".language-switch button").nth(0).click();
  await expect(page.getByRole("button", { name: "Français" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByRole("heading", { name: "Vos espaces" })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "fr");
  await expect(page.getByRole("link", { name: "Espaces" })).toHaveAttribute(
    "title",
    "Espaces",
  );
});


test("the theme control switches the document theme in both directions", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  const tokenResponse = await page.request.get(
    "http://127.0.0.1:8000/__e2e/launch-token?scenario=default",
  );
  expect(tokenResponse.status()).toBe(200);
  const payload: unknown = await tokenResponse.json();
  const token = (payload as { token: string }).token;

  await page.goto(`/#launch=${encodeURIComponent(token)}`);
  await expect(page.getByRole("heading", { name: "Vos espaces" })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");

  await page.getByRole("button", { name: "Mode sombre" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByRole("button", { name: "Mode clair" })).toBeVisible();

  await page.getByRole("button", { name: "Mode clair" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect(page.getByRole("button", { name: "Mode sombre" })).toBeVisible();
});
