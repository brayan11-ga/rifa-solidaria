import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

async function importTypeScript(path) {
  const source = await readFile(new URL(path, import.meta.url), "utf8");
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);
}

const availability = await importTypeScript("./numberAvailability.ts");

test("availability snapshot counts each real number status and selects the requested 100-number block", () => {
  const numbers = [
    { id: 1, number: "100", status: "AVAILABLE" },
    { id: 2, number: "101", status: "RESERVED" },
    { id: 3, number: "102", status: "SOLD" },
    { id: 4, number: "200", status: "AVAILABLE" },
  ];

  assert.deepEqual(availability.countNumberStatuses(numbers), { AVAILABLE: 2, RESERVED: 1, SOLD: 1 });
  assert.deepEqual(availability.getNumberBlock(numbers, 0).map((item) => item.number), ["100", "101", "102"]);
  assert.deepEqual(availability.getNumberBlock(numbers, 1).map((item) => item.number), ["200"]);
});

test("public availability route is independent from order recovery and order mutations", async () => {
  const page = await readFile(new URL("../pages/public/NumberAvailabilityPage.tsx", import.meta.url), "utf8");
  const router = await readFile(new URL("../routes/AppRouter.tsx", import.meta.url), "utf8");
  const service = await readFile(new URL("../services/raffleNumbers.ts", import.meta.url), "utf8");

  assert.match(router, /path="\/numeros-disponibles"\s+element={<NumberAvailabilityPage \/>}/);
  assert.match(page, /getRaffleNumbers\(raffleSite\.id\)/);
  assert.doesNotMatch(page, /\/orders\/recovery|api\.(post|delete|put|patch)/);
  assert.match(service, /api\.get<RaffleNumber\[]>\(`\/raffles\/\$\{raffleId\}\/numbers`\)/);
});

test("public number tiles are disabled and show a letter plus accessible status", async () => {
  const grid = await readFile(new URL("../components/purchase/NumberGrid.tsx", import.meta.url), "utf8");

  assert.match(grid, /readOnly \|\|/);
  assert.match(grid, /onClick=\{readOnly \? undefined/);
  assert.match(grid, /statusInitials\[number\.status\]/);
  assert.match(grid, /statusLabels\[number\.status\]/);
});

test("public availability links to home, purchase, and ticket lookup; reservation and payment screens link back", async () => {
  const page = await readFile(new URL("../pages/public/NumberAvailabilityPage.tsx", import.meta.url), "utf8");
  const hero = await readFile(new URL("../components/sections/Hero.tsx", import.meta.url), "utf8");
  const payment = await readFile(new URL("../components/purchase/PaymentInstructions.tsx", import.meta.url), "utf8");
  const success = await readFile(new URL("../components/purchase/PurchaseSuccess.tsx", import.meta.url), "utf8");
  const ticket = await readFile(new URL("../pages/public/TicketLookupPage.tsx", import.meta.url), "utf8");
  const buy = await readFile(new URL("../pages/public/BuyPage.tsx", import.meta.url), "utf8");
  const continuation = await readFile(new URL("../pages/public/ContinueReservation.tsx", import.meta.url), "utf8");
  const router = await readFile(new URL("../routes/AppRouter.tsx", import.meta.url), "utf8");

  assert.match(page, /to="\/"/);
  assert.match(page, /to="\/comprar"/);
  assert.match(page, /to="\/consultar-boleta"/);
  assert.match(hero, /to="\/numeros-disponibles"/);
  assert.match(payment, /to="\/numeros-disponibles"/);
  assert.match(success, /to="\/numeros-disponibles"/);
  assert.match(ticket, /to="\/numeros-disponibles"/);
  assert.match(buy, /\/orders\/recovery/);
  assert.match(continuation, /\/orders\/recovery\/claim/);
  assert.match(router, /path="\/continuar-reserva"/);
});

test("availability layout retains mobile breakpoints and shared number-grid breakpoints", async () => {
  const pageCss = await readFile(new URL("../pages/public/NumberAvailabilityPage.module.css", import.meta.url), "utf8");
  const gridCss = await readFile(new URL("../components/purchase/NumberGrid.module.css", import.meta.url), "utf8");

  assert.match(pageCss, /@media \(max-width: 640px\)/);
  assert.match(pageCss, /@media \(max-width: 420px\)/);
  assert.match(pageCss, /grid-template-columns: repeat\(3, minmax\(0, 1fr\)\)/);
  assert.match(pageCss, /\.statusSummary \{ grid-template-columns: 1fr; \}/);
  assert.match(pageCss, /\.actions \{ align-items: stretch; flex-direction: column; \}/);
  assert.match(gridCss, /@media \(max-width: 430px\)/);
  assert.match(gridCss, /@media \(max-width: 360px\)/);
  assert.match(gridCss, /grid-template-columns: repeat\(auto-fill, minmax\(46px, 1fr\)\)/);
});
