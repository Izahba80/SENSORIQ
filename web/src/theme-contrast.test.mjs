import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const stylesheet = readFileSync(new URL("./index.css", import.meta.url), "utf8");
const appStylesheet = readFileSync(new URL("./App.css", import.meta.url), "utf8");

function themeTokens(selector) {
  const escapedSelector = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const block = stylesheet.match(new RegExp(`${escapedSelector}\\s*\\{([^}]*)\\}`));
  assert.ok(block, `Missing CSS theme block: ${selector}`);

  return Object.fromEntries(
    [...block[1].matchAll(/--([a-z-]+):\s*(#[0-9a-f]{6});/gi)].map((match) => [
      match[1],
      match[2],
    ]),
  );
}

function relativeLuminance(hex) {
  const channels = [1, 3, 5].map((offset) => {
    const value = Number.parseInt(hex.slice(offset, offset + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function contrastRatio(first, second) {
  const luminances = [relativeLuminance(first), relativeLuminance(second)].sort(
    (a, b) => b - a,
  );
  return (luminances[0] + 0.05) / (luminances[1] + 0.05);
}

function assertContrast(tokens, foreground, background, minimum, description) {
  const ratio = contrastRatio(tokens[foreground], tokens[background]);
  assert.ok(
    ratio >= minimum,
    `${description}: expected at least ${minimum}:1, received ${ratio.toFixed(2)}:1`,
  );
}

test("light theme text colors meet WCAG AA contrast", () => {
  const tokens = themeTokens(":root");
  assertContrast(tokens, "text", "page", 4.5, "Primary text on page");
  assertContrast(tokens, "text", "surface", 4.5, "Primary text on surface");
  assertContrast(tokens, "muted", "surface", 4.5, "Muted text on surface");
  assertContrast(tokens, "muted", "surface-soft", 4.5, "Muted text on soft surface");
  assertContrast(tokens, "accent", "surface", 4.5, "Accent text on surface");
  assertContrast(tokens, "accent", "accent-soft", 4.5, "Accent text on accent surface");
});

test("dark theme text colors meet WCAG AA contrast", () => {
  const tokens = themeTokens(':root[data-theme="dark"]');
  assertContrast(tokens, "text", "page", 4.5, "Primary text on dark page");
  assertContrast(tokens, "text", "surface", 4.5, "Primary text on dark surface");
  assertContrast(tokens, "muted", "surface", 4.5, "Muted text on dark surface");
  assertContrast(tokens, "muted", "surface-soft", 4.5, "Muted text on dark soft surface");
  assertContrast(tokens, "accent", "surface", 4.5, "Accent text on dark surface");
  assertContrast(tokens, "accent", "accent-soft", 4.5, "Accent text on dark accent surface");
});

test("focus indicators meet the 3:1 non-text contrast threshold", () => {
  const light = themeTokens(":root");
  const dark = themeTokens(':root[data-theme="dark"]');
  assertContrast(light, "focus", "page", 3, "Light focus indicator on page");
  assertContrast(light, "focus", "surface", 3, "Light focus indicator on surface");
  assertContrast(light, "focus", "accent-soft", 3, "Light focus indicator on accent surface");
  assertContrast(dark, "focus", "page", 3, "Dark focus indicator on page");
  assertContrast(dark, "focus", "surface", 3, "Dark focus indicator on surface");
  assertContrast(dark, "focus", "accent-soft", 3, "Dark focus indicator on accent surface");
});


test("language controls meet the WCAG 2.2 minimum target size", () => {
  const ruleStart = appStylesheet.indexOf(".language-switch button");
  const ruleEnd = appStylesheet.indexOf("}", ruleStart);
  const languageButtonRule = ruleStart >= 0 ? appStylesheet.slice(ruleStart, ruleEnd) : "";
  assert.ok(languageButtonRule, "Missing language button styles");

  const minWidth = languageButtonRule.match(/min-width:\s*(\d+)px/);
  const minHeight = languageButtonRule.match(/min-height:\s*(\d+)px/);
  assert.ok(minWidth, "Language buttons must declare a minimum width");
  assert.ok(minHeight, "Language buttons must declare a minimum height");
  assert.ok(Number(minWidth[1]) >= 24, "Language button width must be at least 24px");
  assert.ok(Number(minHeight[1]) >= 24, "Language button height must be at least 24px");
});

test("mobile header spacing prevents narrow viewport overflow", () => {
  const mobileStyles = appStylesheet.slice(appStylesheet.indexOf("@media (max-width: 520px)"));
  const topbarRule = mobileStyles.match(/\.topbar\s*\{([^}]*)\}/);
  const breadcrumbRule = mobileStyles.match(/\.breadcrumb\s*\{([^}]*)\}/);
  assert.ok(topbarRule, "Missing mobile topbar styles");
  assert.ok(breadcrumbRule, "Missing mobile breadcrumb styles");
  assert.match(topbarRule[1], /gap:\s*8px/);
  assert.match(breadcrumbRule[1], /min-width:\s*0/);
});


test("error status icon meets the 3:1 non-text contrast threshold", () => {
  const rule = appStylesheet.match(/\.status-icon\s*\{([^}]*)\}/);
  assert.ok(rule, "Missing status icon styles");
  const foreground = rule[1].match(/color:\s*(#[0-9a-f]{6})/i)?.[1];
  const background = rule[1].match(/background:\s*(#[0-9a-f]{6})/i)?.[1];
  assert.ok(foreground, "Status icon must declare a foreground color");
  assert.ok(background, "Status icon must declare a background color");
  const ratio = contrastRatio(foreground, background);
  assert.ok(
    ratio >= 3,
    `Status icon: expected at least 3:1, received ${ratio.toFixed(2)}:1`,
  );
});
