const test = require("node:test");
const assert = require("node:assert");
const { applySettings } = require("./settings");

const attacks = process.env.OPENFIX_ATTACKS
  ? JSON.parse(process.env.OPENFIX_ATTACKS)
  : ['{"__proto__": {"polluted": "yes"}}'];

for (const attack of attacks) {
  test(`user JSON never reaches Object.prototype: ${attack}`, () => {
    try {
      try {
        applySettings({}, attack);
      } catch {}
      assert.strictEqual({}.polluted, undefined, `${attack} polluted Object.prototype`);
    } finally {
      delete Object.prototype.polluted;
    }
  });
}
