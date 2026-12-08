// Helpers for the uploads admin page.
const { execSync } = require("node:child_process");
const path = require("node:path");

const UPLOADS = path.join(__dirname, "uploads");

// Size in bytes of an uploaded file. `name` comes from the query string.
function uploadSize(name) {
  const out = execSync(`wc -c < ${UPLOADS}/${name}`, { encoding: "utf8" });
  return Number(out.trim());
}

module.exports = { uploadSize };
