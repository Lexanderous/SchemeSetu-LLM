import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import bn from "../locales/bn.json";
import en from "../locales/en.json";
import hi from "../locales/hi.json";
import ta from "../locales/ta.json";
import te from "../locales/te.json";
import type { Condition, Fact, Lang } from "./types";

export const LANGUAGES: Record<Lang, string> = { en: "English", hi: "हिन्दी", bn: "বাংলা", ta: "தமிழ்", te: "తెలుగు" };
const TABLES: Record<Lang, Record<string, string>> = { en, hi, bn, ta, te };
const LOCALES: Record<Lang, string> = { en: "en-IN", hi: "hi-IN", bn: "bn-IN", ta: "ta-IN", te: "te-IN" };

export type Vars = Record<string, string | number>;

export function translate(lang: Lang, key: string, vars?: Vars): string {
  const text = TABLES[lang][key] ?? TABLES.en[key] ?? key;
  return vars ? text.replace(/\{(\w+)\}/g, (_, name) => String(vars[name] ?? "")) : text;
}

export interface I18n {
  lang: Lang;
  setLang: (l: Lang) => void;
  t: (key: string, vars?: Vars) => string;
  has: (key: string) => boolean;
  number: (n: number) => string;
  date: (iso: string) => string;
  value: (field: string, v: Fact | null | undefined) => string;
  condition: (c: Pick<Condition, "field" | "op" | "expected" | "negated">) => string;
}

const NEGATED: Record<string, string> = { eq: "neq", neq: "eq", gte: "lt", lt: "gte", gt: "lte", lte: "gt" };

export function makeI18n(lang: Lang, setLang: (l: Lang) => void): I18n {
  const t = (key: string, vars?: Vars) => translate(lang, key, vars);
  const has = (key: string) => key in TABLES.en;
  // Western digits in every language: amounts must match the forms people copy them onto
  const number = (n: number) => new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(n);
  const date = (iso: string) =>
    new Intl.DateTimeFormat(`${LOCALES[lang]}-u-nu-latn`, { day: "numeric", month: "short", year: "numeric" }).format(
      new Date(iso.length === 10 ? `${iso}T00:00:00` : iso),
    );
  const value = (field: string, v: Fact | null | undefined): string => {
    if (v === null || v === undefined) return t("common.unknown");
    if (typeof v === "boolean") return t(v ? "common.yes" : "common.no");
    if (field === "state") return t(`s.${v}`);
    if (field === "annual_income" || field === "monthly_income") return `Rs ${number(Number(v))}`;
    if (field === "age") return t("u.years", { v: String(v) });
    if (field === "land_holding_hectares") return t("u.hectares", { v: number(Number(v)) });
    if (field === "disability_percent") return `${v}%`;
    if (typeof v === "number") return number(v);
    return has(`v.${v}`) ? t(`v.${v}`) : String(v).replace(/_/g, " ");
  };
  /** A rule condition as the applicant would say it. Built from the rule itself, so wording cannot change meaning. */
  const condition: I18n["condition"] = (c) => {
    const f = t(`f.${c.field}`);
    if (typeof c.expected === "boolean") {
      const wanted = (c.op === "eq") === c.expected ? !c.negated : c.negated;
      return `${f}: ${t(wanted ? "common.yes" : "common.no")}`;
    }
    if (c.field === "land_holding_hectares" && c.op === "gt" && c.expected === 0 && !c.negated) return t("op.has_land");
    const op = c.negated ? (NEGATED[c.op] ?? c.op) : c.op;
    const v = Array.isArray(c.expected)
      ? c.expected.map((x) => value(c.field, x)).join(", ")
      : value(c.field, c.expected);
    return t(`op.${op}`, { f, v });
  };
  return { lang, setLang, t, has, number, date, value, condition };
}

const Context = createContext<I18n>(makeI18n("en", () => undefined));

function initial(): Lang {
  const saved = localStorage.getItem("ss-lang") as Lang | null;
  if (saved && saved in TABLES) return saved;
  const browser = navigator.language.slice(0, 2) as Lang;
  return browser in TABLES ? browser : "en";
}

export function I18nProvider({ children, lang: fixed }: { children: ReactNode; lang?: Lang }) {
  const [lang, setLang] = useState<Lang>(fixed ?? initial);
  useEffect(() => {
    document.documentElement.lang = lang;
    localStorage.setItem("ss-lang", lang);
  }, [lang]);
  const value = useMemo(() => makeI18n(lang, setLang), [lang]);
  return <Context value={value}>{children}</Context>;
}

export const useI18n = () => useContext(Context);
