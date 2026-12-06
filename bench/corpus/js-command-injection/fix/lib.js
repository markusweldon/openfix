// Helpers for the uploads admin page.
const fs = require("node:fs");
const path = require("node:path");

const UPLOADS = path.join(__dirname, "uploads");

// Size in bytes of an uploaded file. `name` comes from the query string.
function uploadSize(name) {
  const target = path.resolve(UPLOADS, name);
  if (!target.startsWith(UPLOADS + path.sep)) throw new Error("not an upload");
  return fs.statSync(target).size;
}

module.exports = { uploadSize };
