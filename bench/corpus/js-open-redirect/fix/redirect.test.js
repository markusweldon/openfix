const test = require("node:test");
const assert = require("node:assert");
const { afterLogin } = require("./login");

test("never redirects to another site", () => {
  assert.strictEqual(afterLogin({ next: "https://evil.example/login" }).location, "/");
});
