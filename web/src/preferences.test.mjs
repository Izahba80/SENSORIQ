import assert from "node:assert/strict";
import test from "node:test";
import {
  persistLanguagePreference,
  persistThemePreference,
  readLanguagePreference,
  readThemePreference,
} from "./preferences.mjs";

function createStorage(initial = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem(key) {
      return values.get(key) ?? null;
    },
    setItem(key, value) {
      values.set(key, value);
    },
  };
}

test("saved theme overrides the operating-system preference", () => {
  const storage = createStorage({ "sensoriq.theme": "light" });
  assert.equal(readThemePreference(storage, true), "light");
});

test("invalid or missing theme falls back to the operating-system preference", () => {
  const storage = createStorage({ "sensoriq.theme": "blue" });
  assert.equal(readThemePreference(storage, true), "dark");
  assert.equal(readThemePreference(createStorage(), false), "light");
});

test("theme changes are persisted", () => {
  const storage = createStorage();
  persistThemePreference("dark", storage);
  assert.equal(readThemePreference(storage, false), "dark");
});

test("saved language overrides the browser language", () => {
  const storage = createStorage({ "sensoriq.language": "en" });
  assert.equal(readLanguagePreference(storage, "fr-CA"), "en");
});

test("language fallback supports French variants and defaults other locales to English", () => {
  assert.equal(readLanguagePreference(createStorage(), "fr-CA"), "fr");
  assert.equal(readLanguagePreference(createStorage(), "en-US"), "en");
});

test("language changes are persisted", () => {
  const storage = createStorage();
  persistLanguagePreference("en", storage);
  assert.equal(readLanguagePreference(storage, "fr"), "en");
});

test("unavailable browser storage does not prevent preference fallback", () => {
  const storage = {
    getItem() {
      throw new Error("storage denied");
    },
    setItem() {
      throw new Error("storage denied");
    },
  };
  assert.equal(readThemePreference(storage, true), "dark");
  assert.equal(readLanguagePreference(storage, "fr-FR"), "fr");
  assert.doesNotThrow(() => persistThemePreference("dark", storage));
  assert.doesNotThrow(() => persistLanguagePreference("en", storage));
});
