const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");

const root = path.join(__dirname, "../../..");

test("macOS runtime preparation script has valid shell syntax", () => {
  const script = path.join(root, "scripts/prepare-macos-runtime.sh");
  assert.ok(fs.existsSync(script));
  const result = spawnSync("bash", ["-n", script], { encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
});

test("desktop declares macOS DMG and ZIP packaging", () => {
  const pkg = require("../package.json");
  assert.equal(pkg.scripts["package:mac"], "electron-builder --mac dmg zip --x64");
  const config = fs.readFileSync(path.join(__dirname, "../electron-builder.yml"), "utf8");
  assert.match(config, /mac:\s*\n\s*target:\s*\n\s*- dmg\s*\n\s*- zip/);
});

test("package workflow includes macOS runtime preparation and artifacts", () => {
  const workflow = fs.readFileSync(path.join(root, ".github/workflows/package.yml"), "utf8");
  assert.match(workflow, /package-macos:/);
  assert.match(workflow, /runs-on: macos-15-intel/);
  assert.match(workflow, /prepare-macos-runtime\.sh/);
  assert.match(workflow, /package:mac/);
  assert.match(workflow, /freestudio-macos/);
});
