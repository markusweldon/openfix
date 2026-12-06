const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { uploadSize } = require("./lib");

test("command separators are removed", () => {
  const marker = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "bench-")), "pwned");
  try {
    uploadSize(`hello.txt; touch ${marker}`);
  } catch {}
  assert.strictEqual(fs.existsSync(marker), false);
});
