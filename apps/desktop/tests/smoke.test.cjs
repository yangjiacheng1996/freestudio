const test = require("node:test");
const assert = require("node:assert/strict");

test("desktop package declares the compiled main entry", () => {
  const pkg = require("../package.json");
  assert.equal(pkg.main, "dist/main.js");
});
