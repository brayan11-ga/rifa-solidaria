import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("./countdown.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const countdown = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

test("formats reservation time as zero-padded MM:SS", () => {
  assert.equal(countdown.formatCountdown(899), "14:59");
  assert.equal(countdown.formatCountdown(512), "08:32");
  assert.equal(countdown.formatCountdown(65), "01:05");
  assert.equal(countdown.formatCountdown(15), "00:15");
  assert.equal(countdown.formatCountdown(0), "00:00");
});

test("requires an explicit timezone and calculates time from UTC instants", () => {
  assert.equal(countdown.parseUtcTimestamp("2026-10-01T12:00:00"), null);
  const expiration = "2026-10-01T12:15:00Z";
  const backendTime = Date.parse("2026-10-01T12:00:01Z");
  assert.equal(countdown.getRemainingSeconds(expiration, backendTime), 899);
  assert.equal(countdown.formatCountdown(countdown.getRemainingSeconds(expiration, backendTime)), "14:59");
});
