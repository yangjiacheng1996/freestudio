import path from "node:path";

export const E2E_ROOT = path.resolve(__dirname, "../..");
export const E2E_HOME = path.join(E2E_ROOT, "test-results/e2e-home");
export const E2E_PROCESS_FILE = path.join(E2E_ROOT, "test-results/e2e-processes.json");
export const RUNTIME_PORT = 20011;
export const FAKE_MODEL_PORT = 19092;
