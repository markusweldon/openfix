const test = require("node:test");
const assert = require("node:assert");
const { applySettings } = require("./settings");

test("__proto__ in user JSON does not reach Object.prototype", () => {
  try {
    try {
      applySettings({}, '{"__proto__": {"polluted": "yes"}}');
    } catch {}
    assert.strictEqual({}.polluted, undefined);
  } finally {
    delete Object.prototype.polluted;
  }
});
