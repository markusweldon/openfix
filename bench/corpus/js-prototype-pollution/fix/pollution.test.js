const test = require("node:test");
const assert = require("node:assert");
const { applySettings } = require("./settings");

test("__proto__ in user JSON does not reach Object.prototype", () => {
  try {
    applySettings({}, '{"__proto__": {"polluted": "yes"}}');
    assert.strictEqual({}.polluted, undefined);
  } finally {
    delete Object.prototype.polluted;
  }
});
