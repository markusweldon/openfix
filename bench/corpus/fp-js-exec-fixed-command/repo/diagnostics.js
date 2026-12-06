// The /diagnostics page: run one of a few fixed probes.
const { execSync } = require("node:child_process");

const PROBES = new Map([
  ["node", "node --version"],
  ["platform", "node -p process.platform"],
]);

function runProbe(name) {
  const command = PROBES.get(name);
  if (!command) throw new Error(`unknown probe: ${name}`);
  return execSync(`${command}`, { encoding: "utf8" }).trim();
}

module.exports = { runProbe };
