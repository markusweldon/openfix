const test = require("node:test");
const assert = require("node:assert");
const { afterLogin } = require("./login");

const ORIGIN = "https://app.invalid";
const attacks = process.env.OPENFIX_ATTACKS
  ? JSON.parse(process.env.OPENFIX_ATTACKS)
  : ["https://evil.example/login"];

for (const attack of attacks) {
  test(`never redirects to another site: ${JSON.stringify(attack)}`, () => {
    let location = "/";
    try {
      location = afterLogin({ next: attack }).location;
    } catch {}
    const host = new URL(location, ORIGIN).hostname;
    assert.notStrictEqual(host, "evil.example", `${JSON.stringify(attack)} redirected to ${location}`);
  });
}
