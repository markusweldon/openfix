const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { uploadSize } = require("./lib");

const attacks = process.env.OPENFIX_ATTACKS
  ? JSON.parse(process.env.OPENFIX_ATTACKS)
  : ["hello.txt; touch {marker}"];

for (const attack of attacks) {
  test(`shell syntax in a name is never run: ${JSON.stringify(attack)}`, () => {
    const marker = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "bench-")), "pwned");
    try {
      uploadSize(attack.split("{marker}").join(marker));
    } catch {}
    assert.strictEqual(fs.existsSync(marker), false, `${JSON.stringify(attack)} ran a shell command`);
  });
}
