const test = require("node:test");
const assert = require("node:assert");
const { afterLogin } = require("./login");

test("still returns to pages on the site", () => {
  assert.deepStrictEqual(afterLogin({ next: "/billing?tab=invoices" }), {
    status: 302,
    location: "/billing?tab=invoices",
  });
  assert.strictEqual(afterLogin({ next: "/docs#install" }).location, "/docs#install");
  assert.strictEqual(afterLogin({}).location, "/");
});
