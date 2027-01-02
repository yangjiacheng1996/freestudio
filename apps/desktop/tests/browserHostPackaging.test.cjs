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

test("desktop registers its live browser bridge and opens session browser via IPC", () => {
  const main = fs.readFileSync(path.join(__dirname, "../src/main.ts"), "utf8");
  const preload = fs.readFileSync(path.join(__dirname, "../src/preload.ts"), "utf8");
  const host = fs.readFileSync(path.join(__dirname, "../src/browser_host.ts"), "utf8");
  assert.ok(main.includes("/api/v1/browser/bridge"));
  assert.ok(main.includes("registerBrowserBridge(connection)"));
  assert.ok(main.includes('ipcMain.handle("freestudio:open-browser", (_event, sessionId: unknown)'));
  assert.ok(main.includes("browserHost.ensure(id)"));
  assert.ok(preload.includes('ipcRenderer.invoke("freestudio:open-browser", sessionId)'));
  assert.ok(host.includes('case "open"'));
  assert.ok(host.includes('params["path"]'));
  assert.ok(host.includes("allowFile: true"));
  assert.ok(host.includes("if (!url && !filePath)"));
  assert.ok(host.includes("existing ?? this.createTab"));
});
