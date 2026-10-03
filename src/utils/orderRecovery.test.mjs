import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("./orderRecovery.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const recovery = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

test("only active public purchase states are automatically restored", () => {
  assert.equal(recovery.canContinuePublicOrder("PENDING_PAYMENT"), true);
  assert.equal(recovery.canContinuePublicOrder("RESERVATION"), true);
  assert.equal(recovery.canContinuePublicOrder("PENDING_REVIEW"), true);
  assert.equal(recovery.canContinuePublicOrder("APPROVED"), false);
  assert.equal(recovery.canContinuePublicOrder("REJECTED"), false);
  assert.equal(recovery.canContinuePublicOrder("EXPIRED"), false);
  assert.equal(recovery.canContinuePublicOrder("CANCELLED"), false);
});

test("a ticket can start an independent purchase while review is pending or after a terminal status", () => {
  assert.equal(recovery.canStartNewPurchase("PENDING_REVIEW"), true);
  assert.equal(recovery.canStartNewPurchase("APPROVED"), true);
  assert.equal(recovery.canStartNewPurchase("REJECTED"), true);
  assert.equal(recovery.canStartNewPurchase("EXPIRED"), true);
  assert.equal(recovery.canStartNewPurchase("PENDING_PAYMENT"), false);
  assert.equal(recovery.canStartNewPurchase("RESERVATION"), false);
  assert.equal(recovery.canStartNewPurchase("CANCELLED"), false);
});
