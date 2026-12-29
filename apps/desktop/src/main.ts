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
  shell,
  type OpenDialogOptions,
} from "electron";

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
const agentBrowserWindows = new Map<string, BrowserWindow>();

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
      env: {
        ...process.env,
        PYTHONUNBUFFERED: "1",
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

function ensureAgentBrowserWindow(sessionId = "default"): BrowserWindow {
  const existing = agentBrowserWindows.get(sessionId);
  if (existing && !existing.isDestroyed()) {
    return existing;
  }
  const window = new BrowserWindow({
    width: 1100,
    height: 800,
    title: "freestudio 浏览器",
    webPreferences: {
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webviewTag: false,
      partition: `persist:freestudio-agent-browser-${encodeURIComponent(sessionId)}`,
    },
  });
  window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  window.webContents.on("will-navigate", (event, url) => {
    if (url !== "about:blank" && !/^https?:/i.test(url)) {
      event.preventDefault();
    }
  });
  window.on("closed", () => {
    if (agentBrowserWindows.get(sessionId) === window) {
      agentBrowserWindows.delete(sessionId);
    }
  });
  void window.loadURL("about:blank");
  agentBrowserWindows.set(sessionId, window);
  return window;
}

function stringParam(params: Record<string, unknown>, key: string): string {
  const value = params[key];
  if (typeof value !== "string" || !value) {
    throw new Error(`missing or invalid parameter: ${key}`);
  }
  return value;
}

async function loadBrowserUrl(window: BrowserWindow, url: string): Promise<void> {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    throw new Error("invalid URL");
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("only http/https URLs are allowed");
  }
  await window.webContents.loadURL(parsed.toString());
}

async function browserSnapshot(window: BrowserWindow): Promise<unknown> {
  const script = String.raw`(() => {
    const text = (document.body && document.body.innerText ? document.body.innerText : "").slice(0, 20000);
    const elements = [];
    const nodes = document.querySelectorAll("a,button,input,textarea,select,[role='button']");
    let ref = 1;
    for (const node of nodes) {
      if (elements.length >= 200) break;
      const el = node;
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 && rect.height === 0) continue;
      const marker = String(ref++);
      el.setAttribute("data-freestudio-ref", marker);
      let label = "";
      if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement || el instanceof HTMLSelectElement) {
        label = el.value || el.getAttribute("placeholder") || el.getAttribute("aria-label") || "";
      } else {
        label = el.innerText || el.getAttribute("aria-label") || "";
      }
      elements.push({
        ref: marker,
        selector: '[data-freestudio-ref="' + marker + '"]',
        tag: el.tagName.toLowerCase(),
        type: el.getAttribute("type") || "",
        text: String(label).replace(/\s+/g, " ").trim().slice(0, 160),
      });
    }
    return { url: location.href, title: document.title, text, elements };
  })()`;
  return window.webContents.executeJavaScript(script, true);
}

async function handleBrowserAction(
  action: string,
  params: Record<string, unknown>,
): Promise<unknown> {
  const sessionId =
    typeof params["sessionId"] === "string" && params["sessionId"]
      ? params["sessionId"]
      : "default";
  const window = ensureAgentBrowserWindow(sessionId);
  switch (action) {
    case "open": {
      const url = stringParam(params, "url");
      await loadBrowserUrl(window, url);
      window.show();
      window.focus();
      return { url: window.webContents.getURL(), title: window.webContents.getTitle() };
    }
    case "snapshot":
      return browserSnapshot(window);
    case "click": {
      const selector = stringParam(params, "selector");
      await window.webContents.executeJavaScript(
        `(() => {
          const el = document.querySelector(${JSON.stringify(selector)});
          if (!el) throw new Error("element not found");
          el.scrollIntoView({ block: "center" });
          if (typeof el.click === "function") el.click();
          else el.dispatchEvent(new MouseEvent("click", { bubbles: true }));
          return true;
        })()`,
        true,
      );
      return { clicked: true, selector };
    }
    case "type": {
      const selector = stringParam(params, "selector");
      const text = typeof params["text"] === "string" ? params["text"] : "";
      const submit = params["submit"] === true;
      await window.webContents.executeJavaScript(
        `(() => {
          const el = document.querySelector(${JSON.stringify(selector)});
          if (!el) throw new Error("element not found");
          if ("focus" in el) el.focus();
          if ("value" in el) el.value = ${JSON.stringify(text)};
          else el.textContent = ${JSON.stringify(text)};
          el.dispatchEvent(new Event("input", { bubbles: true }));
          el.dispatchEvent(new Event("change", { bubbles: true }));
          if (${submit ? "true" : "false"}) {
            if (el.form && typeof el.form.requestSubmit === "function") el.form.requestSubmit();
            else el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
          }
          return true;
        })()`,
        true,
      );
      return { typed: true, selector };
    }
    case "scroll": {
      const deltaY = typeof params["delta_y"] === "number" ? params["delta_y"] : 600;
      await window.webContents.executeJavaScript(`window.scrollBy(0, ${Math.trunc(deltaY)})`, true);
      return { scrolled: deltaY };
    }
    case "screenshot": {
      const image = await window.webContents.capturePage();
      return { png_base64: image.toPNG().toString("base64") };
    }
    case "fetch": {
      const url = stringParam(params, "url");
      await loadBrowserUrl(window, url);
      return browserSnapshot(window);
    }
    case "search": {
      const query = stringParam(params, "query");
      const url = `https://html.duckduckgo.com/html/?q=${encodeURIComponent(query)}`;
      await loadBrowserUrl(window, url);
      return browserSnapshot(window);
    }
    default:
      throw new Error(`unsupported browser action: ${action}`);
  }
}

function sendJson(response: http.ServerResponse, statusCode: number, payload: unknown): void {
  const body = JSON.stringify(payload);
  response.statusCode = statusCode;
  response.setHeader("Content-Type", "application/json; charset=utf-8");
  response.setHeader("Content-Length", Buffer.byteLength(body));
  response.end(body);
}

function isLoopbackHost(hostHeader: string | undefined): boolean {
  if (!hostHeader) {
    return true;
  }
  if (hostHeader.startsWith("[::1]")) {
    return true;
  }
  const hostname = hostHeader.split(":")[0];
  return hostname === "127.0.0.1" || hostname === "localhost" || hostname === "::1";
}

async function readJsonBody(request: http.IncomingMessage): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = [];
  let total = 0;
  for await (const chunk of request) {
    const buffer = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    total += buffer.length;
    if (total > 2 * 1024 * 1024) {
      throw new Error("request too large");
    }
    chunks.push(buffer);
  }
  const body = JSON.parse(Buffer.concat(chunks).toString("utf8")) as unknown;
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    throw new Error("invalid JSON body");
  }
  return body as Record<string, unknown>;
}

async function handleBridgeRequest(
  request: http.IncomingMessage,
  response: http.ServerResponse,
): Promise<void> {
  if (!isLoopbackHost(request.headers.host)) {
    sendJson(response, 403, { ok: false, error: "forbidden host" });
    return;
  }
  try {
    if (request.method !== "POST" || request.url !== "/command") {
      sendJson(response, 404, { ok: false, error: "not found" });
      return;
    }
    if (request.headers.authorization !== `Bearer ${bridgeToken}`) {
      sendJson(response, 401, { ok: false, error: "unauthorized" });
      return;
    }
    const body = await readJsonBody(request);
    const action = body["action"];
    if (typeof action !== "string") {
      throw new Error("missing action");
    }
    const params =
      body["params"] && typeof body["params"] === "object" && !Array.isArray(body["params"])
        ? (body["params"] as Record<string, unknown>)
        : {};
    const result = await handleBrowserAction(action, params);
    sendJson(response, 200, { ok: true, result });
  } catch (error) {
    sendJson(response, 400, {
      ok: false,
      error: error instanceof Error ? error.message : String(error),
    });
  }
}

async function startBrowserBridge(): Promise<void> {
  const server = http.createServer((request, response) => {
    void handleBridgeRequest(request, response);
  });
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => resolve());
  });
  bridgeServer = server;
  bridgePort = (server.address() as AddressInfo).port;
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

void app.whenReady().then(async () => {
  await startBrowserBridge().catch((error) => {
    console.error("Failed to start browser bridge", error);
  });
  ipcMain.handle("freestudio:get-connection", () => ensureRuntimeConnection());
  ipcMain.handle("freestudio:open-browser", () => {
    const window = ensureAgentBrowserWindow();
    window.show();
    window.focus();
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
  createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on("before-quit", () => {
  bridgeServer?.close();
  if (runtimeProcess && runtimeProcess.exitCode === null) {
    runtimeProcess.kill();
  }
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
