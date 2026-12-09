"use client";

import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { LANG_COOKIE, type Lang } from "./lang";

export type { Lang } from "./lang";
export type Text = Record<Lang, string>;

const LOCALE: Record<Lang, string> = { pl: "pl-PL", en: "en-GB" };

function pluralPl(n: number, one: string, few: string, many: string): string {
  const n10 = n % 10;
  const n100 = n % 100;
  if (n === 1) return one;
  if (n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)) return few;
  return many;
}

export interface Translator {
  (pl: string, en: string): string;
  lang: Lang;
  locale: string;
  /** Pick from a `{ pl, en }` pair. */
  x: (text: Text) => string;
  /** Plural noun: Polish 1 / 2–4 / 5+ forms, English singular / plural. */
  plural: (n: number, pl: [one: string, few: string, many: string], en: [one: string, other: string]) => string;
  num: (n: number | null | undefined) => string;
  date: (iso: string | null | undefined) => string;
  dateTime: (iso: string | null | undefined) => string;
}

export function makeTranslator(lang: Lang): Translator {
  const locale = LOCALE[lang];
  const num = new Intl.NumberFormat(locale);
  const date = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric" });
  const dateTime = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const t = ((pl: string, en: string) => (lang === "pl" ? pl : en)) as Translator;
  t.lang = lang;
  t.locale = locale;
  t.x = (text) => text[lang];
  t.plural = (n, pl, en) => (lang === "pl" ? pluralPl(n, ...pl) : n === 1 ? en[0] : en[1]);
  t.num = (n) => (n === null || n === undefined ? "–" : num.format(n));
  t.date = (iso) => (iso ? date.format(new Date(iso)) : "–");
  t.dateTime = (iso) => (iso ? dateTime.format(new Date(iso)) : "–");
  return t;
}

const LangContext = createContext<{ t: Translator; setLang: (l: Lang) => void } | null>(null);

export function LangProvider({ initial, children }: { initial: Lang; children: React.ReactNode }) {
  const qc = useQueryClient();
  const [lang, setLangState] = useState<Lang>(initial);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  const setLang = useCallback(
    (l: Lang) => {
      document.cookie = `${LANG_COOKIE}=${l}; path=/; max-age=31536000; samesite=lax`;
      setLangState(l);
      qc.invalidateQueries(); // labels coming from the API follow the new language
    },
    [qc],
  );
  const value = useMemo(() => ({ t: makeTranslator(lang), setLang }), [lang, setLang]);
  return <LangContext.Provider value={value}>{children}</LangContext.Provider>;
}

function useLangContext() {
  const ctx = useContext(LangContext);
  if (!ctx) throw new Error("useT must be used inside <LangProvider>");
  return ctx;
}

export const useT = () => useLangContext().t;
export const useSetLang = () => useLangContext().setLang;
