// German first: the language is German unless this cookie says otherwise (set by the header button).
export const LOCALES = ["de", "en"] as const;
export type Locale = (typeof LOCALES)[number];
export const DEFAULT_LOCALE: Locale = "de";
export const LOCALE_COOKIE = "nocap_lang";

export function isLocale(value: unknown): value is Locale {
  return LOCALES.some((locale) => locale === value);
}
