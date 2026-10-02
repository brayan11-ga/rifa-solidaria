import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("./ticketCode.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const ticketCode = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

test("ticket display uses the persisted public code and never derives a code from the sequential ID", () => {
  assert.equal(ticketCode.formatPublicTicketCode({ id: 5, public_code: "RS-K7M4P9Q2X6W8D3H5" }), "RS-K7M4P9Q2X6W8D3H5");
  assert.equal(ticketCode.formatPublicTicketCode({ id: 5 }), undefined);
  assert.equal(ticketCode.normalizePublicTicketCode(" rs-k7m4p9q2x6w8d3h5 "), "RS-K7M4P9Q2X6W8D3H5");
  assert.equal(ticketCode.normalizePublicTicketCode("RS-000005"), null);
});
