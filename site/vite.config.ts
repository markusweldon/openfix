import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig, type Plugin } from "vite";

/** The version in the repo's src/openfix/__init__.py, stamped into the page at build time. Never hardcode it. */
function openfixVersion(): string {
  try {
    const src = readFileSync(fileURLToPath(new URL("../src/openfix/__init__.py", import.meta.url)), "utf8");
    const m = src.match(/__version__\s*=\s*["'](\d+\.\d+\.\d+)["']/);
    if (m) return m[1];
  } catch {
    /* building outside the repo: the page fetches the latest release at runtime instead */
  }
  return "0.0.0";
}

const version = openfixVersion();
const short = version.split(".").slice(0, 2).join(".");

const stampVersion = (): Plugin => ({
  name: "openfix-version",
  transformIndexHtml: (html) => html.replaceAll("%OPENFIX_VERSION_SHORT%", short).replaceAll("%OPENFIX_VERSION%", version),
});

export default defineConfig({ plugins: [stampVersion()] });
