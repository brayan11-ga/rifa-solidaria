import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("./adminOrderActions.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const actions = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

const superAdmin = { id: 1, role: "SUPER_ADMIN" };
const admin = { id: 2, role: "ADMIN" };
const order = (status, sale_type = "PUBLIC", receipt = null, created_by_admin_id = 1) => ({ status, sale_type, receipt, created_by_admin_id });

test("admin actions follow order status and do not expose editable actions for terminal orders", () => {
  assert.equal(actions.canEditOrderBuyer(order("RESERVATION", "MANUAL", null, admin.id), admin), true);
  assert.equal(actions.canEditOrderBuyer(order("PENDING_REVIEW"), superAdmin), true);
  assert.equal(actions.canEditOrderBuyer(order("APPROVED"), superAdmin), true);
  for (const status of ["REJECTED", "EXPIRED", "CANCELLED"]) {
    assert.equal(actions.canEditOrderBuyer(order(status), superAdmin), false);
    assert.equal(actions.canEditOrderNumbers(order(status), superAdmin), false);
    assert.equal(actions.canCancelOrder(order(status), superAdmin), false);
  }
  assert.equal(actions.canEditOrderNumbers(order("PENDING_PAYMENT"), superAdmin), true);
  assert.equal(actions.canEditOrderNumbers(order("PENDING_REVIEW", "PUBLIC", { id: 1 }), superAdmin), false);
  assert.equal(actions.canEditOrderNumbers(order("APPROVED", "PUBLIC"), superAdmin), false);
  assert.equal(actions.canEditOrderNumbers(order("APPROVED", "MANUAL"), superAdmin), true);
  assert.equal(actions.canEditOrderNumbers(order("APPROVED", "MANUAL", { id: 1 }), superAdmin), false);
  assert.equal(actions.canEditOrderNumbers(order("RESERVATION", "MANUAL", null, 1), admin), false);
  assert.equal(actions.canEditOrderBuyer(order("PENDING_REVIEW", "MANUAL", null, admin.id), admin), false);
  assert.equal(actions.canEditOrderNumbers(order("APPROVED", "MANUAL", null, admin.id), admin), false);
});

test("approved manual-sale corrections require stronger confirmation and retain their larger legacy limit", () => {
  const approvedManualSale = order("APPROVED", "MANUAL");
  assert.equal(actions.requiresCancellationConfirmation(approvedManualSale), true);
  assert.equal(actions.editableNumberLimit(approvedManualSale), 900);
  assert.equal(actions.editableNumberLimit(order("RESERVATION", "MANUAL")), 5);
  assert.equal(actions.selectionLimitReached(5, 5), true);
  assert.equal(actions.selectionLimitReached(4, 5), false);
  assert.equal(actions.selectionLimitReached(5, undefined), false);
});
