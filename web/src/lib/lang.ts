/**
 * Two UI languages. Texts live next to where they are used as `t("Polski", "English")`,
 * so a missing translation is a type error, not a blank label.
 * The choice is kept in the `lang` cookie, which the API also reads for its own labels.
 */
export const LANGS = ["pl", "en"] as const;
export type Lang = (typeof LANGS)[number];
export const LANG_COOKIE = "lang";
export function isLang(v: unknown): v is Lang {
  return typeof v === "string" && (LANGS as readonly string[]).includes(v);
}

/** Language from the cookie, else from the browser's Accept-Language (Polish → pl, anything else → en). */
export function pickLang(cookie: string | undefined, acceptLanguage: string | null | undefined): Lang {
  if (isLang(cookie)) return cookie;
  return /^pl\b/i.test((acceptLanguage ?? "").trim()) ? "pl" : "en";
}
