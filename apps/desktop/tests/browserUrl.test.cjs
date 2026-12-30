const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const ts = require("typescript");

function loadNormalize() {
  const filename = path.join(__dirname, "../src/browserUrl.ts");
  const output = ts.transpileModule(fs.readFileSync(filename, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const module = { exports: {} };
  vm.runInNewContext(output, { module, exports: module.exports, URL, console });
  return module.exports.normalizeBrowserUrl;
}

test("browser URL normalization accepts common user input", () => {
  const normalize = loadNormalize();
  assert.equal(normalize("www.baidu.com"), "http://www.baidu.com/");
  assert.equal(normalize("localhost:5173"), "http://localhost:5173/");
  assert.equal(normalize("https://example.com/path"), "https://example.com/path");
  assert.throws(() => normalize("ftp://example.com"), /only http\/https/);
  assert.throws(() => normalize("not a url"), /invalid URL/);
});
