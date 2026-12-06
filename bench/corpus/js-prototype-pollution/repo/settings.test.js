const test = require("node:test");
const assert = require("node:assert");
const { applySettings } = require("./settings");

test("user settings override defaults", () => {
  const out = applySettings({ theme: "light", editor: { tabs: 2, wrap: true } }, '{"editor": {"tabs": 4}}');
  assert.deepStrictEqual(out, { theme: "light", editor: { tabs: 4, wrap: true } });
});
