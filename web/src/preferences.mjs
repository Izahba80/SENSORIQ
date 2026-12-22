const THEME_KEY = "sensoriq.theme";
const LANGUAGE_KEY = "sensoriq.language";

function browserStorage() {
  try {
    return globalThis.localStorage;
  } catch {
    return undefined;
  }
}

function systemPrefersDark() {
  try {
    return globalThis.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
  } catch {
    return false;
  }
}

function browserLanguage() {
  try {
    return globalThis.navigator?.language ?? "fr";
  } catch {
    return "fr";
  }
}

function read(storage, key) {
  try {
    return storage?.getItem(key) ?? null;
  } catch {
    return null;
  }
}

function write(storage, key, value) {
  try {
    storage?.setItem(key, value);
  } catch {
    // Preferences are optional; storage failures must not block the application.
  }
}

export function readThemePreference(storage = browserStorage(), prefersDark = systemPrefersDark()) {
  const stored = read(storage, THEME_KEY);
  if (stored === "light" || stored === "dark") return stored;
  return prefersDark ? "dark" : "light";
}

export function readLanguagePreference(storage = browserStorage(), language = browserLanguage()) {
  const stored = read(storage, LANGUAGE_KEY);
  if (stored === "fr" || stored === "en") return stored;
  return language.toLowerCase().startsWith("fr") ? "fr" : "en";
}

export function persistThemePreference(theme, storage = browserStorage()) {
  write(storage, THEME_KEY, theme);
}

export function persistLanguagePreference(language, storage = browserStorage()) {
  write(storage, LANGUAGE_KEY, language);
}
