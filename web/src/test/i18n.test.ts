import { describe, expect, it } from "vitest";
import bn from "../locales/bn.json";
import en from "../locales/en.json";
import hi from "../locales/hi.json";
import ta from "../locales/ta.json";
import te from "../locales/te.json";
import { makeI18n } from "../lib/i18n";
import type { Lang } from "../lib/types";

const tables: Record<string, Record<string, string>> = { en, hi, bn, ta, te };
const sources = import.meta.glob("../**/*.tsx", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const slots = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join();

describe("translations", () => {
  it.each(["hi", "bn", "ta", "te"])("%s has every string, with the same placeholders", (lang) => {
    expect(Object.keys(tables[lang]).sort()).toEqual(Object.keys(en).sort());
    for (const [key, text] of Object.entries(tables.en)) expect(slots(tables[lang][key]), key).toBe(slots(text));
  });

  it("defines every key the code uses", () => {
    const used = Object.values(sources).flatMap((s) => [...s.matchAll(/\bt\("([\w.]+)"/g)].map((m) => m[1]));
    expect(used.length).toBeGreaterThan(150);
    expect(used.filter((k) => !(k in en))).toEqual([]);
  });

  it("never changes a rule's number or direction, in any language", () => {
    for (const lang of Object.keys(tables) as Lang[]) {
      const { condition } = makeI18n(lang, () => undefined);
      const least = condition({ field: "age", op: "gte", expected: 60, negated: false });
      const most = condition({ field: "age", op: "lte", expected: 60, negated: false });
      const income = condition({ field: "annual_income", op: "lte", expected: 250000, negated: false });
      expect(least).toContain("60");
      expect(income).toContain("2,50,000");
      expect(least).not.toBe(most);
      // "not (age >= 60)" must read as "below 60", never as "60 or more"
      const under = condition({ field: "age", op: "gte", expected: 60, negated: true });
      expect(under).toBe(condition({ field: "age", op: "lt", expected: 60, negated: false }));
      // an exclusion on a yes/no fact flips the answer
      const tax = { field: "is_income_taxpayer", op: "eq", expected: true };
      expect(condition({ ...tax, negated: true })).toBe(condition({ ...tax, expected: false, negated: false }));
      expect(condition({ ...tax, negated: true })).not.toBe(condition({ ...tax, negated: false }));
    }
  });
});
