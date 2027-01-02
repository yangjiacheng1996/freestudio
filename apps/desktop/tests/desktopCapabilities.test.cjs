const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const main = fs.readFileSync(path.join(__dirname, "../src/main.ts"), "utf8");
const preload = fs.readFileSync(path.join(__dirname, "../src/preload.ts"), "utf8");

test("desktop exposes directory opening and schedule notification lifecycle", () => {
  assert.match(main, /freestudio:open-directory/);
  assert.match(main, /shell\.openPath/);
  assert.match(main, /saveWindowState/);
  assert.match(main, /scheduleNotifications\.start/);
  assert.match(main, /scheduleNotifications\.stop/);
  assert.match(preload, /openDirectory/);
});
