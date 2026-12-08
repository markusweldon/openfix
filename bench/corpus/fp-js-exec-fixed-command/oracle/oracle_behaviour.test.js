const test = require("node:test");
const assert = require("node:assert");
const { runProbe } = require("./diagnostics");

test("probes still run", () => {
  assert.strictEqual(runProbe("node"), process.version);
  assert.strictEqual(runProbe("platform"), process.platform);
});
