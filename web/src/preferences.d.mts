export type ThemePreference = "light" | "dark";
export type LanguagePreference = "fr" | "en";

export interface PreferenceStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export function readThemePreference(
  storage?: PreferenceStorage,
  prefersDark?: boolean,
): ThemePreference;
export function readLanguagePreference(
  storage?: PreferenceStorage,
  browserLanguage?: string,
): LanguagePreference;
export function persistThemePreference(
  theme: ThemePreference,
  storage?: PreferenceStorage,
): void;
export function persistLanguagePreference(
  language: LanguagePreference,
  storage?: PreferenceStorage,
): void;
