const test = require("node:test");
const assert = require("node:assert");
const { runProbe } = require("./diagnostics");

test("runs a probe", () => {
  assert.strictEqual(runProbe("node"), process.version);
});
