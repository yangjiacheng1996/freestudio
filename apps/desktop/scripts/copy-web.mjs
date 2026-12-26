import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const webDist = path.resolve(scriptDir, "../../web/dist");
const target = path.resolve(scriptDir, "../dist/web");

if (!fs.existsSync(webDist)) {
  console.error(`Web build output not found: ${webDist}`);
  process.exit(1);
}

fs.rmSync(target, { recursive: true, force: true });
fs.mkdirSync(path.dirname(target), { recursive: true });
fs.cpSync(webDist, target, { recursive: true });
console.log(`Copied web UI to ${target}`);
