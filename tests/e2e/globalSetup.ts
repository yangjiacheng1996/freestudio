import fs from "node:fs";
import path from "node:path";

import { readConnection } from "./helpers";
import { delay, startProcess, stopProcess } from "./processUtils";
import { E2E_HOME, E2E_PROCESS_FILE, E2E_ROOT, FAKE_MODEL_PORT, RUNTIME_PORT } from "./paths";

export default async function globalSetup(): Promise<void> {
  fs.rmSync(E2E_HOME, { recursive: true, force: true });
  fs.mkdirSync(E2E_HOME, { recursive: true });
  fs.mkdirSync(path.dirname(E2E_PROCESS_FILE), { recursive: true });
  const env = { ...process.env, HOME: E2E_HOME, USERPROFILE: E2E_HOME };
  const fake = startProcess(
    process.execPath,
    [path.join(__dirname, "fake_model_server.cjs")],
    E2E_ROOT,
    env,
    "inherit",
  );
  const runtime = startProcess(
    "uv",
    ["run", "--frozen", "python", "-m", "freestudio_runtime", "serve", "--host", "127.0.0.1", "--port", String(RUNTIME_PORT)],
    path.join(E2E_ROOT, "runtime"),
    env,
  );
  if (!fake.pid || !runtime.pid) {
    throw new Error("Failed to start E2E processes");
  }
  fs.writeFileSync(E2E_PROCESS_FILE, JSON.stringify({ fakePid: fake.pid, runtimePid: runtime.pid }));

  try {
    let connected = false;
    for (let attempt = 0; attempt < 150; attempt += 1) {
      if (fs.existsSync(path.join(E2E_HOME, ".freestudio.toml"))) {
        try {
          const connection = readConnection();
          const response = await fetch(`${connection.baseUrl}/api/v1/health`, {
            headers: {
              Authorization: `Bearer ${connection.token}`,
              "X-Freestudio-Instance": connection.instanceId,
            },
          });
          if (response.ok) {
            connected = true;
            break;
          }
        } catch {
          // Runtime is still starting; retry until the deadline.
        }
      }
      await delay(200);
    }
    if (!connected) {
      throw new Error("E2E runtime did not become healthy");
    }
    for (let attempt = 0; attempt < 50; attempt += 1) {
      try {
        const response = await fetch(`http://127.0.0.1:${FAKE_MODEL_PORT}/v1/models`);
        if (response.ok) {
          return;
        }
      } catch {
        // Fake model is still starting; retry until the deadline.
      }
      await delay(100);
    }
    throw new Error("E2E fake model did not become ready");
  } catch (error) {
    await stopProcess(runtime.pid);
    await stopProcess(fake.pid);
    throw error;
  }
}
