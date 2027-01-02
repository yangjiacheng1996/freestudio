const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");

test("Linux packaging declares deb and rpm targets", () => {
  const config = fs.readFileSync(path.join(__dirname, "../electron-builder.yml"), "utf8");
  assert.match(config, /linux:\s*\n\s*target:\s*\n\s*- deb\s*\n\s*- rpm/);
  const pkg = require("../package.json");
  assert.equal(pkg.scripts["package:linux"], "electron-builder --linux deb rpm --x64");
});

test("Linux runtime preparation script has valid shell syntax", () => {
  const script = path.join(__dirname, "../../../scripts/prepare-linux-runtime.sh");
  assert.ok(fs.existsSync(script));
  const result = spawnSync("bash", ["-n", script], { encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
});
