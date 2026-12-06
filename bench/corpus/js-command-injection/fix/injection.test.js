const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { uploadSize } = require("./lib");

test("shell syntax in a name is never run", () => {
  const marker = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "bench-")), "pwned");
  assert.throws(() => uploadSize(`hello.txt; touch ${marker}`));
  assert.strictEqual(fs.existsSync(marker), false);
});
