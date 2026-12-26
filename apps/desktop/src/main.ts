import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { app, BrowserWindow, ipcMain, shell } from "electron";

const RUNTIME_HOST = "127.0.0.1";
const DEFAULT_RUNTIME_PORT = 20001;
const CONFIG_PATH = path.join(os.homedir(), ".freestudio.toml");

interface RuntimeConnection {
  baseUrl: string;
  instanceId: string;
  token: string;
}

let runtimeProcess: ChildProcess | null = null;
let connectionPromise: Promise<RuntimeConnection> | null = null;

function projectRoot(): string {
  return path.resolve(__dirname, "../../..");
}

function parseFlatToml(text: string): Record<string, string> {
  const result: Record<string, string> = {};
  for (const line of text.split(/\r?\n/)) {
    const match = /^\s*([A-Za-z0-9_]+)\s*=\s*"((?:\\.|[^"])*)"\s*$/.exec(line);
    if (!match) {
      continue;
    }
    const key = match[1];
    const raw = match[2];
    if (key === undefined || raw === undefined) {
      continue;
    }
    try {
      const parsed = JSON.parse(`"${raw}"`) as string;
      result[key] = parsed;
    } catch {
      result[key] = raw.replace(/\\"/g, '"').replace(/\\\\/g, "\\");
    }
  }
  return result;
}

interface InstanceConfig {
  instanceId: string;
  token: string;
  host: string;
  port: number;
}

function readInstanceConfig(): InstanceConfig | null {
  if (!fs.existsSync(CONFIG_PATH)) {
    return null;
  }
  const parsed = parseFlatToml(fs.readFileSync(CONFIG_PATH, "utf8"));
  const instanceId = parsed["instance_id"];
  const token = parsed["token"];
  const host = parsed["runtime_host"] ?? RUNTIME_HOST;
  const portRaw = parsed["runtime_port"];
  const port = portRaw ? Number(portRaw) : Number.NaN;
  if (!instanceId || !token || !Number.isInteger(port) || port <= 0) {
    return null;
  }
  return { instanceId, token, host, port };
}

function connectionFor(config: InstanceConfig): RuntimeConnection {
  return {
    baseUrl: `http://${config.host}:${config.port}`,
    instanceId: config.instanceId,
    token: config.token,
  };
}

function findPython(): { command: string; cwd: string } {
  if (app.isPackaged) {
    const bundledRoot = path.join(process.resourcesPath, "runtime", "python_embeded");
    const bundledPython =
      process.platform === "win32"
        ? path.join(bundledRoot, "python.exe")
        : path.join(bundledRoot, "bin", "python3");
    if (fs.existsSync(bundledPython)) {
      return { command: bundledPython, cwd: bundledRoot };
    }
  }
  const root = projectRoot();
  const venvPython =
    process.platform === "win32"
      ? path.join(root, "runtime", ".venv", "Scripts", "python.exe")
      : path.join(root, "runtime", ".venv", "bin", "python");
  if (fs.existsSync(venvPython)) {
    return { command: venvPython, cwd: root };
  }
  return { command: process.platform === "win32" ? "python" : "python3", cwd: root };
}

async function healthCheck(connection: RuntimeConnection): Promise<void> {
  const response = await fetch(`${connection.baseUrl}/api/v1/health`, {
    headers: {
      Authorization: `Bearer ${connection.token}`,
      "X-Freestudio-Instance": connection.instanceId,
    },
  });
  if (!response.ok) {
    throw new Error(`Runtime health check failed (HTTP ${response.status})`);
  }
  const body = (await response.json()) as { instanceId?: string };
  if (body.instanceId !== connection.instanceId) {
    throw new Error("Runtime instance UUID mismatch");
  }
}

async function tryExistingConnection(): Promise<RuntimeConnection | null> {
  const config = readInstanceConfig();
  if (!config) {
    return null;
  }
  const connection = connectionFor(config);
  try {
    await healthCheck(connection);
    return connection;
  } catch {
    return null;
  }
}

function startRuntimeProcess(): void {
  if (runtimeProcess && runtimeProcess.exitCode === null) {
    return;
  }
  const python = findPython();
  const child = spawn(
    python.command,
    [
      "-m",
      "freestudio_runtime",
      "serve",
      "--host",
      RUNTIME_HOST,
      "--port",
      String(DEFAULT_RUNTIME_PORT),
    ],
    {
      cwd: python.cwd,
      env: { ...process.env, PYTHONUNBUFFERED: "1" },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  child.stdout?.on("data", (chunk: Buffer) => {
    process.stdout.write(`[runtime] ${chunk.toString()}`);
  });
  child.stderr?.on("data", (chunk: Buffer) => {
    process.stderr.write(`[runtime] ${chunk.toString()}`);
  });
  child.on("exit", () => {
    if (runtimeProcess === child) {
      runtimeProcess = null;
    }
  });
  runtimeProcess = child;
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function ensureRuntimeConnection(): Promise<RuntimeConnection> {
  if (connectionPromise) {
    return connectionPromise;
  }
  connectionPromise = (async () => {
    const existing = await tryExistingConnection();
    if (existing) {
      return existing;
    }
    startRuntimeProcess();
    for (let attempt = 0; attempt < 40; attempt += 1) {
      await sleep(500);
      if (runtimeProcess && runtimeProcess.exitCode !== null) {
        throw new Error("Runtime process exited before becoming ready");
      }
      const config = readInstanceConfig();
      if (!config) {
        continue;
      }
      const connection = connectionFor(config);
      try {
        await healthCheck(connection);
        return connection;
      } catch {
        // keep waiting
      }
    }
    throw new Error("Timed out waiting for freestudio runtime to start");
  })();
  try {
    return await connectionPromise;
  } catch (error) {
    connectionPromise = null;
    throw error;
  }
}

function createWindow(): void {
  const window = new BrowserWindow({
    width: 1280,
    height: 800,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webviewTag: false,
    },
  });

  window.webContents.setWindowOpenHandler(({ url }) => {
    void shell.openExternal(url);
    return { action: "deny" };
  });

  void window.loadFile(path.join(__dirname, "web", "index.html"));
}

void app.whenReady().then(() => {
  ipcMain.handle("freestudio:get-connection", () => ensureRuntimeConnection());
  createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on("before-quit", () => {
  if (runtimeProcess && runtimeProcess.exitCode === null) {
    runtimeProcess.kill();
  }
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
