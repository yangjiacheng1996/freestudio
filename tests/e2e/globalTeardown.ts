import fs from "node:fs";

import { stopProcess } from "./processUtils";
import { E2E_HOME, E2E_PROCESS_FILE } from "./paths";

export default async function globalTeardown(): Promise<void> {
  if (fs.existsSync(E2E_PROCESS_FILE)) {
    const processes = JSON.parse(fs.readFileSync(E2E_PROCESS_FILE, "utf8")) as {
      fakePid?: number;
      runtimePid?: number;
    };
    if (processes.runtimePid) {
      stopProcess(processes.runtimePid);
    }
    if (processes.fakePid) {
      stopProcess(processes.fakePid);
    }
    fs.rmSync(E2E_PROCESS_FILE, { force: true });
  }
  fs.rmSync(E2E_HOME, { recursive: true, force: true });
}
