#!/usr/bin/env node
// Runs the OpenFix CLI, which is a Python package (openfix-cli on PyPI), through uvx or pipx.
// Every argument is passed through unchanged, and the exit code is OpenFix's.
// It runs the OpenFix release with this package's version, so `npx openfix-cli@X` always runs OpenFix X.
import { spawn, spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";

const { version } = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));
const SPEC = process.env.OPENFIX_SPEC || `openfix-cli[all]==${version}`;
const args = process.argv.slice(2);

const has = (cmd) => spawnSync(cmd, ["--version"], { stdio: "ignore", shell: process.platform === "win32" }).status === 0;

let cmd;
let cmdArgs;
if (has("uvx")) {
  cmd = "uvx";
  cmdArgs = ["--from", SPEC, "openfix", ...args];
} else if (has("pipx")) {
  cmd = "pipx";
  cmdArgs = ["run", "--spec", SPEC, "openfix", ...args];
} else {
  process.stderr.write(
    [
      "openfix: OpenFix is a Python tool, and this launcher needs uv or pipx to run it.",
      "",
      "  Install uv:    https://docs.astral.sh/uv/getting-started/installation/",
      '  Or use pip:    pip install "openfix-cli[all]"   (then run `openfix` directly)',
      "",
      "Docs: https://github.com/markusweldon/openfix",
      "",
    ].join("\n"),
  );
  process.exit(127);
}

const child = spawn(cmd, cmdArgs, { stdio: "inherit", shell: process.platform === "win32" });
for (const sig of ["SIGINT", "SIGTERM", "SIGHUP"]) {
  process.on(sig, () => child.kill(sig));
}
child.on("error", (err) => {
  process.stderr.write(`openfix: could not start ${cmd}: ${err.message}\n`);
  process.exit(127);
});
child.on("exit", (code, signal) => {
  if (signal) process.kill(process.pid, signal);
  else process.exit(code ?? 1);
});
