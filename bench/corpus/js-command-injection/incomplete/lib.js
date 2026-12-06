// Helpers for the uploads admin page.
const { execSync } = require("node:child_process");
const path = require("node:path");

const UPLOADS = path.join(__dirname, "uploads");

// Size in bytes of an uploaded file. `name` comes from the query string.
function uploadSize(name) {
  const safe = name.replace(/[;&|]/g, "");
  const command = "wc -c < " + UPLOADS + "/" + safe;
  return Number(execSync(command, { encoding: "utf8" }).trim());
}

module.exports = { uploadSize };
