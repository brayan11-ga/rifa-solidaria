import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("./orderStatusPolling.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const polling = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

test("status polling uses one 7-second timer, avoids overlapping requests, and clears on cleanup", async () => {
  const timers = new Map();
  let nextId = 0;
  let delay = 0;
  let calls = 0;
  let finishRequest;
  const scheduler = {
    setInterval(callback, delayMs) {
      delay = delayMs;
      const id = ++nextId;
      timers.set(id, callback);
      return id;
    },
    clearInterval(id) { timers.delete(id); },
  };
  const cleanup = polling.startOrderStatusPolling(() => {
    calls += 1;
    return new Promise((resolve) => { finishRequest = resolve; });
  }, scheduler);

  assert.equal(timers.size, 1);
  assert.equal(delay, 7000);
  const tick = [...timers.values()][0];
  tick();
  tick();
  assert.equal(calls, 1);
  finishRequest();
  await new Promise((resolve) => setImmediate(resolve));
  tick();
  assert.equal(calls, 2);
  cleanup();
  assert.equal(timers.size, 0);
  tick();
  assert.equal(calls, 2);
});
