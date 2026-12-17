export const LOCALES = ["en", "te", "hi", "ta"] as const;

export type Locale = (typeof LOCALES)[number];

export const DEFAULT_LOCALE: Locale = "en";
export const LOCALE_COOKIE = "qwater_locale";

export const LOCALE_META: Record<
  Locale,
  { code: string; label: string; nativeLabel: string; langTag: string }
> = {
  en: { code: "EN", label: "English", nativeLabel: "EN", langTag: "en" },
  te: { code: "TE", label: "Telugu", nativeLabel: "తెలుగు", langTag: "te" },
  hi: { code: "HI", label: "Hindi", nativeLabel: "हिन्दी", langTag: "hi" },
  ta: { code: "TA", label: "Tamil", nativeLabel: "தமிழ்", langTag: "ta" },
};

export function isValidLocale(value: string | undefined | null): value is Locale {
  if (!value) return false;
  return (LOCALES as readonly string[]).includes(value);
}
