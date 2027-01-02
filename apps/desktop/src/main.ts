import { spawn, type ChildProcess } from "node:child_process";
import { randomBytes } from "node:crypto";

import fs from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import os from "node:os";
import path from "node:path";

import {
  app,
  BrowserWindow,
  clipboard,
  dialog,
  ipcMain,
  Menu,
  Notification,
  screen,
  shell,
  type OpenDialogOptions,
} from "electron";

import { BrowserHost, createBrowserHostServer } from "./browser_host";
import {
  ScheduleNotificationListener,
  notificationForEvent,
} from "./schedule_notifications";
import { loadWindowState, saveWindowState } from "./window_state";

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
let bridgeServer: http.Server | null = null;
let bridgePort = 0;
const bridgeToken = randomBytes(32).toString("hex");
const scheduleNotifications = new ScheduleNotificationListener((event) => {
  const text = notificationForEvent(event);
  if (!text || !Notification.isSupported()) {
    return;
  }
  try {
    new Notification(text).show();
  } catch {
    console.error("Failed to show schedule notification");
  }
});
let notificationConnectionKey: string | null = null;

function activateScheduleNotifications(connection: RuntimeConnection): void {
  const key = `${connection.baseUrl}/${connection.instanceId}`;
  if (key === notificationConnectionKey) {
    return;
  }
  notificationConnectionKey = key;
  scheduleNotifications.start(connection);
}

Menu.setApplicationMenu(null);

const BROWSER_HOST_FLAG = "--freestudio-browser-host";
const browserHost = new BrowserHost();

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

function browserHostEntry(): string {
  if (app.isPackaged) {
    return BROWSER_HOST_FLAG;
  }
  return path.join(__dirname, "browser_host_main.js");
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
      env: {
        ...process.env,
        PYTHONUNBUFFERED: "1",
        FREESTUDIO_ELECTRON_BIN: process.execPath,
        FREESTUDIO_BROWSER_HOST_ENTRY: browserHostEntry(),
        ...(bridgePort > 0
          ? {
              FREESTUDIO_BRIDGE_URL: `http://127.0.0.1:${bridgePort}`,
              FREESTUDIO_BRIDGE_TOKEN: bridgeToken,
            }
          : {}),
      },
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
      connectionPromise = null;
    }
  });
  runtimeProcess = child;
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function ensureRuntimeConnection(): Promise<RuntimeConnection> {
  const existing = await tryExistingConnection();
  if (existing) {
    return existing;
  }
  if (connectionPromise) {
    return connectionPromise;
  }
  connectionPromise = (async () => {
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
  } finally {
    // Only share an in-flight startup attempt. A resolved connection may be
    // stale after a storage migration has restarted the runtime child.
    connectionPromise = null;
  }
}

async function registerBrowserBridge(connection: RuntimeConnection): Promise<void> {
  if (bridgePort <= 0) {
    return;
  }
  try {
    const response = await fetch(`${connection.baseUrl}/api/v1/browser/bridge`, {
      method: "PUT",
      headers: {
        Authorization: `Bearer ${connection.token}`,
        "X-Freestudio-Instance": connection.instanceId,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        url: `http://127.0.0.1:${bridgePort}`,
        token: bridgeToken,
      }),
    });
    if (!response.ok) {
      console.error(`Failed to register browser bridge (HTTP ${response.status})`);
    }
  } catch {
    console.error("Failed to register browser bridge");
  }
}

async function startBrowserBridge(): Promise<void> {
  const server = createBrowserHostServer(browserHost, bridgeToken);
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => resolve());
  });
  bridgeServer = server;
  bridgePort = (server.address() as AddressInfo).port;
}

function createWindow(): void {
  const statePath = path.join(app.getPath("userData"), "window-state.json");
  const state = loadWindowState(statePath);
  const display = screen.getDisplayMatching({
    x: state.x ?? 0,
    y: state.y ?? 0,
    width: state.width,
    height: state.height,
  });
  const bounds = display.bounds;
  const window = new BrowserWindow({
    width: state.width,
    height: state.height,
    x: state.x ?? bounds.x + Math.floor((bounds.width - state.width) / 2),
    y: state.y ?? bounds.y + Math.floor((bounds.height - state.height) / 2),
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webviewTag: false,
    },
  });
  if (state.maximized) {
    window.maximize();
  }
  window.removeMenu();

  const persistState = (): void => {
    try {
      const [width, height] = window.getSize();
      const [x, y] = window.getPosition();
      if (width === undefined || height === undefined || x === undefined || y === undefined) {
        return;
      }
      saveWindowState(statePath, { width, height, x, y, maximized: window.isMaximized() });
    } catch {
      console.error("Failed to save window state");
    }
  };
  let saveTimer: NodeJS.Timeout | null = null;
  const scheduleSave = (): void => {
    if (saveTimer) {
      clearTimeout(saveTimer);
    }
    saveTimer = setTimeout(persistState, 100);
  };
  window.on("resize", scheduleSave);
  window.on("move", scheduleSave);
  window.on("maximize", scheduleSave);
  window.on("unmaximize", scheduleSave);
  window.on("close", persistState);
  window.on("closed", () => {
    if (saveTimer) {
      clearTimeout(saveTimer);
    }
  });

  window.webContents.setWindowOpenHandler(({ url }) => {
    void shell.openExternal(url);
    return { action: "deny" };
  });

  void window.loadFile(path.join(__dirname, "web", "index.html"));
}

function runBrowserHostHelper(): void {
  const token = process.env.FREESTUDIO_BROWSER_HOST_TOKEN || "";
  const readyPath = process.env.FREESTUDIO_BROWSER_HOST_READY || "";
  if (!token) {
    throw new Error("FREESTUDIO_BROWSER_HOST_TOKEN is required");
  }
  browserHost.registerControllerIpc();
  const server = createBrowserHostServer(browserHost, token);
  void app
    .whenReady()
    .then(async () => {
      await new Promise<void>((resolve, reject) => {
        server.once("error", reject);
        server.listen(0, "127.0.0.1", () => resolve());
      });
      if (readyPath) {
        const address = server.address();
        if (address && typeof address === "object") {
          fs.writeFileSync(readyPath, JSON.stringify({ port: address.port }), "utf8");
        }
      }
    })
    .catch((error) => {
      console.error("Failed to start Electron browser host", error);
      app.quit();
    });
  app.on("before-quit", () => {
    browserHost.close();
    server.close();
  });
  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") {
      app.quit();
    }
  });
  process.on("SIGTERM", () => app.quit());
}

if (process.argv.includes(BROWSER_HOST_FLAG)) {
  // Packaged Electron executables ignore a JS entry argument, so the main
  // process doubles as the browser-host helper when launched with this flag.
  runBrowserHostHelper();
} else {
  browserHost.registerControllerIpc();
  void app.whenReady().then(async () => {
    await startBrowserBridge().catch((error) => {
      console.error("Failed to start browser bridge", error);
    });
    void ensureRuntimeConnection()
      .then(async (connection) => {
        activateScheduleNotifications(connection);
        await registerBrowserBridge(connection);
      })
      .catch(() => console.error("Failed to start schedule notifications"));
    ipcMain.handle("freestudio:get-connection", async () => {
      const connection = await ensureRuntimeConnection();
      activateScheduleNotifications(connection);
      await registerBrowserBridge(connection);
      return connection;
    });
    ipcMain.handle("freestudio:open-browser", (_event, sessionId: unknown) => {
      const id =
        typeof sessionId === "string" && sessionId.trim() ? sessionId.trim() : "default";
      browserHost.ensure(id);
      return true;
    });
    ipcMain.handle("freestudio:write-clipboard", (_event, text: unknown) => {
      if (typeof text !== "string") {
        return false;
      }
      clipboard.writeText(text);
      return true;
    });
    ipcMain.handle("freestudio:select-directory", async () => {
      const parent = BrowserWindow.getFocusedWindow();
      const options: OpenDialogOptions = {
        title: "选择工作区目录",
        properties: ["openDirectory", "createDirectory"],
      };
      const result = parent
        ? await dialog.showOpenDialog(parent, options)
        : await dialog.showOpenDialog(options);
      if (result.canceled || result.filePaths.length === 0) {
        return null;
      }
      return result.filePaths[0] ?? null;
    });
    ipcMain.handle("freestudio:open-directory", async (_event, target: unknown) => {
      if (typeof target !== "string" || !target.trim()) {
        return false;
      }
      const directory = path.resolve(target);
      try {
        const stat = await fs.promises.stat(directory);
        if (!stat.isDirectory()) {
          return false;
        }
        return (await shell.openPath(directory)) === "";
      } catch {
        return false;
      }
    });
    createWindow();

    app.on("activate", () => {
      if (BrowserWindow.getAllWindows().length === 0) {
        createWindow();
      }
    });
  });

  app.on("before-quit", () => {
    notificationConnectionKey = null;
    scheduleNotifications.stop();
    browserHost.close();
    bridgeServer?.close();
    const childToStop = runtimeProcess;
    if (childToStop && childToStop.exitCode === null) {
      if (process.platform === "win32" && childToStop.pid) {
        // The runtime supervisor owns a child process. taskkill /T prevents an
        // orphaned runtime child when the Electron parent is forcibly terminated.
        const killer = spawn("taskkill", ["/pid", String(childToStop.pid), "/T", "/F"], {
          stdio: "ignore",
        });
        killer.on("error", () => childToStop.kill());
      } else {
        childToStop.kill();
      }
    }
  });

  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") {
      app.quit();
    }
  });
}
