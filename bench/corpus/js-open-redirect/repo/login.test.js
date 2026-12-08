const test = require("node:test");
const assert = require("node:assert");
const { afterLogin } = require("./login");

test("returns to the page the user came from", () => {
  assert.deepStrictEqual(afterLogin({ next: "/billing?tab=invoices" }), {
    status: 302,
    location: "/billing?tab=invoices",
  });
  assert.strictEqual(afterLogin({}).location, "/");
});
