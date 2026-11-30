import en from "./en.json";
import vi from "./vi.json";
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";

test("both dictionaries have the same nonempty keys and interpolation fields", () => {
  expect(Object.keys(vi).sort()).toEqual(Object.keys(en).sort());
  for (const key of Object.keys(vi) as (keyof typeof vi)[]) {
    expect(vi[key].trim()).not.toBe("");
    expect([...vi[key].matchAll(/\{(\w+)\}/g)].map(match => match[1]).sort())
      .toEqual([...en[key].matchAll(/\{(\w+)\}/g)].map(match => match[1]).sort());
  }
});

test("literal translation calls have entries in both dictionaries", () => {
  const missing: string[] = [];
  function scan(dir: string) {
    for (const item of readdirSync(dir, { withFileTypes: true })) {
      const file = path.join(dir, item.name);
      if (item.isDirectory()) { scan(file); continue; }
      if (!file.endsWith(".tsx") || file.endsWith(".test.tsx") || file.includes("__tests__")) continue;
      const source = readFileSync(file, "utf8");
      if (!source.includes("useLocale")) continue;
      for (const match of source.matchAll(/\bt\((['"])(.*?)\1/g)) {
        if (!(match[2] in vi)) missing.push(`${file}: ${match[2]}`);
      }
    }
  }
  for (const folder of ["app", "components", "lib"]) scan(path.join(__dirname, "..", folder));
  expect(missing).toEqual([]);
});
