import path from "node:path";
import { defineConfig } from "@playwright/test";

import { E2E_HOME, E2E_ROOT } from "./tests/e2e/paths";

export default defineConfig({
  testDir: "./tests/e2e",
  globalSetup: "./tests/e2e/globalSetup.ts",
  globalTeardown: "./tests/e2e/globalTeardown.ts",
  workers: 1,
  fullyParallel: false,
  timeout: 120000,
  use: {
    baseURL: "http://127.0.0.1:5174",
    headless: true,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  webServer: {
    command: "node node_modules/vite/bin/vite.js --force --host 127.0.0.1 --port 5174",
    cwd: path.join(E2E_ROOT, "apps/web"),
    url: "http://127.0.0.1:5174",
    reuseExistingServer: false,
    timeout: 120000,
    env: { ...process.env, HOME: E2E_HOME, USERPROFILE: E2E_HOME },
  },
});
