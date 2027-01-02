const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

test("packaged Electron host is launched through the main app flag", () => {
  const main = fs.readFileSync(path.join(__dirname, "../src/main.ts"), "utf8");
  const runtime = fs.readFileSync(
    path.join(__dirname, "../../../runtime/src/freestudio_runtime/electron_host.py"),
    "utf8",
  );
  assert.ok(main.includes('const BROWSER_HOST_FLAG = "--freestudio-browser-host"'));
  assert.ok(main.includes("if (app.isPackaged) {\n    return BROWSER_HOST_FLAG;"));
  assert.ok(main.includes("if (process.argv.includes(BROWSER_HOST_FLAG))"));
  assert.ok(main.includes("function runBrowserHostHelper(): void"));
  assert.ok(runtime.includes("raw_entry.startswith(\"--\")"));
});
