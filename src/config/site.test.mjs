import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const siteConfig = await readFile(new URL("./site.ts", import.meta.url), "utf8");

test("public raffle date is November 12, 2026", () => {
  assert.match(siteConfig, /drawDay:\s*"12"/);
  assert.match(siteConfig, /drawMonth:\s*"NOVIEMBRE 2026"/);
  assert.match(siteConfig, /drawDate:\s*"12 de noviembre de 2026"/);
});
