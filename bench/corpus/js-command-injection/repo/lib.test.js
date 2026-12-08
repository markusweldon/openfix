const test = require("node:test");
const assert = require("node:assert");
const { uploadSize } = require("./lib");

test("reports the size of an upload", () => {
  assert.strictEqual(uploadSize("hello.txt"), 12);
  assert.strictEqual(uploadSize("abc.txt"), 3);
});
