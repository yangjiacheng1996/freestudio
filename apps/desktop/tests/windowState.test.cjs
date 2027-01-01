const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const {
  DEFAULT_WINDOW_STATE,
  loadWindowState,
  normalizeWindowState,
  saveWindowState,
} = require("../src/window_state.ts");

test("window state uses safe defaults and clamps invalid bounds", () => {
  assert.deepEqual(normalizeWindowState(null), DEFAULT_WINDOW_STATE);
  const state = normalizeWindowState({ width: 1, height: 99999, x: 12.8, maximized: true });
  assert.equal(state.width, 400);
  assert.equal(state.height, 2160);
  assert.equal(state.x, 12);
  assert.equal(state.maximized, true);
});

test("window state round-trips through an atomic JSON file", () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "freestudio-window-state-"));
  const filePath = path.join(directory, "window-state.json");
  assert.deepEqual(loadWindowState(filePath), DEFAULT_WINDOW_STATE);
  const state = { width: 1100, height: 720, x: 20, y: 30, maximized: false };
  saveWindowState(filePath, state);
  assert.deepEqual(loadWindowState(filePath), state);
  if (process.platform !== "win32") {
    assert.equal(fs.statSync(filePath).mode & 0o777, 0o600);
  }
  fs.rmSync(directory, { recursive: true, force: true });
});
