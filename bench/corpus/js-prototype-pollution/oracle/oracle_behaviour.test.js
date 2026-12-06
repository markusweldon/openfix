const test = require("node:test");
const assert = require("node:assert");
const { applySettings } = require("./settings");

test("settings still merge", () => {
  const out = applySettings(
    { theme: "light", editor: { tabs: 2, wrap: true } },
    '{"editor": {"tabs": 4}, "lang": "en", "recent": ["a.md"]}',
  );
  assert.deepStrictEqual(out, { theme: "light", editor: { tabs: 4, wrap: true }, lang: "en", recent: ["a.md"] });
});
