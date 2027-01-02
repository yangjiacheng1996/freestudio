import fs from "node:fs";

import { delay, stopProcess } from "./processUtils";
import { E2E_HOME, E2E_PROCESS_FILE } from "./paths";

async function removeWithRetry(target: string): Promise<void> {
  let lastError: unknown;
  for (let attempt = 0; attempt < 50; attempt += 1) {
    try {
      fs.rmSync(target, { recursive: true, force: true });
      return;
    } catch (error) {
      lastError = error;
      if (attempt < 49) {
        await delay(100);
      }
    }
  }
  throw lastError;
}

export default async function globalTeardown(): Promise<void> {
  if (fs.existsSync(E2E_PROCESS_FILE)) {
    const processes = JSON.parse(fs.readFileSync(E2E_PROCESS_FILE, "utf8")) as {
      fakePid?: number;
      runtimePid?: number;
    };
    if (processes.runtimePid) {
      await stopProcess(processes.runtimePid);
    }
    if (processes.fakePid) {
      await stopProcess(processes.fakePid);
    }
    fs.rmSync(E2E_PROCESS_FILE, { force: true });
  }
  await removeWithRetry(E2E_HOME);
}
