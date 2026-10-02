import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("./numberSelection.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const selection = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

test("public number selection allows five, prevents a sixth, and allows replacing a deselected number", () => {
  let selected = [];
  for (const number of ["100", "101", "102", "103", "104"]) {
    selected = selection.toggleNumberSelection(selected, number, "AVAILABLE", 5);
  }
  assert.equal(selected.length, 5);
  assert.deepEqual(selection.toggleNumberSelection(selected, "105", "AVAILABLE", 5), selected);

  selected = selection.toggleNumberSelection(selected, "102", "AVAILABLE", 5);
  assert.equal(selected.length, 4);
  selected = selection.toggleNumberSelection(selected, "105", "AVAILABLE", 5);
  assert.deepEqual(selected, ["100", "101", "103", "104", "105"]);
});

test("unavailable numbers cannot be added while selected numbers can always be removed", () => {
  assert.deepEqual(selection.toggleNumberSelection(["100"], "101", "RESERVED", 5), ["100"]);
  assert.deepEqual(selection.toggleNumberSelection(["100"], "100", "SOLD", 5), []);
});
