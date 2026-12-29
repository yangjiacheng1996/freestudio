const test = require("node:test");
const assert = require("node:assert/strict");

test("extension manifest declares the expected capabilities", () => {
  const manifest = require("../extension/manifest.json");
  assert.equal(manifest.manifest_version, 3);
  assert.equal(manifest.background.service_worker, "background.js");
  assert.equal(manifest.action.default_popup, "popup.html");
  assert.equal(manifest.options_page, "options.html");
  assert.ok(manifest.permissions.includes("debugger"));
  assert.ok(manifest.permissions.includes("scripting"));
  assert.ok(manifest.optional_host_permissions.includes("<all_urls>"));
});
