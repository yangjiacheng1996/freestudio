import http from "node:http";
import path from "node:path";

import { BrowserWindow, ipcMain } from "electron";

const CONTROLLER_HTML = `<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>freestudio 地址</title>
    <style>
      body { font-family: sans-serif; margin: 16px; color: #1f2937; }
      .row { display: flex; gap: 8px; }
      input { flex: 1; padding: 8px; box-sizing: border-box; }
      button { padding: 8px 16px; cursor: pointer; }
      #status { margin-top: 8px; color: #64748b; font-size: 12px; }
    </style>
  </head>
  <body>
    <div class="row">
      <input id="url" type="url" placeholder="http://localhost:5173/" aria-label="网址" />
      <button id="open" type="button">打开</button>
    </div>
    <div id="status" role="status">输入 http(s) 网址后点击打开</div>
    <script>
      const input = document.querySelector("#url");
      const button = document.querySelector("#open");
      const status = document.querySelector("#status");
      async function openPage() {
        button.disabled = true;
        status.textContent = "正在打开...";
        try {
          const result = await window.freestudioBrowser.navigate(input.value);
          if (!result.ok) throw new Error(result.error || "打开失败");
          status.textContent = "已打开";
        } catch (error) {
          status.textContent = error instanceof Error ? error.message : String(error);
        } finally {
          button.disabled = false;
        }
      }
      button.addEventListener("click", () => void openPage());
      input.addEventListener("keydown", (event) => {
        if (event.key === "Enter") void openPage();
      });
    </script>
  </body>
</html>`;

/** A session-scoped Electron Chromium host that can run in the desktop app or a helper process. */
export class BrowserHost {
  private readonly windows = new Map<string, BrowserWindow>();
  private readonly controllers = new Map<string, BrowserWindow>();
  private readonly controllerSessions = new Map<number, string>();

  ensureWindow(sessionId = "default"): BrowserWindow {
    const existing = this.windows.get(sessionId);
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
      if (this.windows.get(sessionId) === window) {
        this.windows.delete(sessionId);
      }
    });
    void window.loadURL("about:blank");
    this.windows.set(sessionId, window);
    return window;
  }

  ensure(sessionId = "default"): BrowserWindow {
    const window = this.ensureWindow(sessionId);
    const controller = this.ensureController(sessionId);
    window.show();
    controller.show();
    controller.focus();
    return window;
  }

  private ensureController(sessionId: string): BrowserWindow {
    const existing = this.controllers.get(sessionId);
    if (existing && !existing.isDestroyed()) {
      return existing;
    }
    const window = new BrowserWindow({
      width: 720,
      height: 120,
      title: "freestudio 地址",
      webPreferences: {
        preload: path.join(__dirname, "browser_controller_preload.js"),
        contextIsolation: true,
        sandbox: true,
        nodeIntegration: false,
        webviewTag: false,
      },
    });
    window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
    this.controllers.set(sessionId, window);
    this.controllerSessions.set(window.webContents.id, sessionId);
    window.on("closed", () => {
      this.controllers.delete(sessionId);
      this.controllerSessions.delete(window.webContents.id);
    });
    void window.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(CONTROLLER_HTML)}`);
    return window;
  }

  registerControllerIpc(): void {
    ipcMain.handle("freestudio:browser-navigate", async (event, url: unknown) => {
      const sessionId = this.controllerSessions.get(event.sender.id);
      if (!sessionId) {
        return { ok: false, error: "invalid browser controller" };
      }
      if (typeof url !== "string" || !url.trim()) {
        return { ok: false, error: "请输入网址" };
      }
      try {
        await this.handle("open", { url: url.trim(), sessionId });
        return { ok: true };
      } catch (error) {
        return { ok: false, error: error instanceof Error ? error.message : String(error) };
      }
    });
  }

  close(): void {
    for (const window of this.controllers.values()) {
      if (!window.isDestroyed()) {
        window.close();
      }
    }
    this.controllers.clear();
    this.controllerSessions.clear();
    for (const window of this.windows.values()) {
      if (!window.isDestroyed()) {
        window.close();
      }
    }
    this.windows.clear();
  }

  private stringParam(params: Record<string, unknown>, key: string): string {
    const value = params[key];
    if (typeof value !== "string" || !value) {
      throw new Error(`missing or invalid parameter: ${key}`);
    }
    return value;
  }

  private async loadBrowserUrl(window: BrowserWindow, url: string): Promise<string> {
    let parsed: URL;
    try {
      parsed = new URL(url);
    } catch {
      throw new Error("invalid URL");
    }
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      throw new Error("only http/https URLs are allowed");
    }

    let timeout: ReturnType<typeof setTimeout> | undefined;
    let cleanup = (): void => {};
    const finished = new Promise<void>((resolve, reject) => {
      const onFinish = (): void => {
        cleanup();
        resolve();
      };
      const onFail = (_event: unknown, _errorCode: number, errorDescription: string): void => {
        cleanup();
        reject(new Error(`page load failed: ${errorDescription}`));
      };
      cleanup = (): void => {
        window.webContents.removeListener("did-finish-load", onFinish);
        window.webContents.removeListener("did-fail-load", onFail);
        if (timeout !== undefined) {
          clearTimeout(timeout);
        }
      };
      timeout = setTimeout(() => {
        cleanup();
        reject(new Error("page load timeout"));
      }, 30_000);
      window.webContents.once("did-finish-load", onFinish);
      window.webContents.once("did-fail-load", onFail);
    });

    try {
      await Promise.all([
        window.webContents.loadURL(parsed.toString()),
        finished,
      ]);
    } finally {
      cleanup();
    }
    return parsed.toString();
  }

  private async browserSnapshot(window: BrowserWindow): Promise<unknown> {
    const script = String.raw`(async () => {
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const interactiveSelector = "a,button,input,textarea,select,[role='button']";
      if (!document.querySelector(interactiveSelector)) {
        await new Promise((resolve) => {
          const timeout = setTimeout(resolve, 2000);
          const observer = new MutationObserver(() => {
            if (document.querySelector(interactiveSelector)) {
              clearTimeout(timeout);
              observer.disconnect();
              resolve();
            }
          });
          observer.observe(document.body, { childList: true, subtree: true });
        });
      }
      const text = (document.body && document.body.innerText ? document.body.innerText : "").slice(0, 20000);
      const elements = [];
      const nodes = document.querySelectorAll(interactiveSelector);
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

  async handle(action: string, params: Record<string, unknown>): Promise<unknown> {
    const sessionId =
      typeof params["sessionId"] === "string" && params["sessionId"]
        ? params["sessionId"]
        : "default";
    const window = this.ensureWindow(sessionId);
    switch (action) {
      case "ensure":
        this.ensure(sessionId);
        return { sessionId };
      case "open": {
        const url = this.stringParam(params, "url");
        const loadedUrl = await this.loadBrowserUrl(window, url);
        window.show();
        window.focus();
        return { url: loadedUrl, title: window.webContents.getTitle() };
      }
      case "snapshot":
        return this.browserSnapshot(window);
      case "click": {
        const selector = this.stringParam(params, "selector");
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
        const selector = this.stringParam(params, "selector");
        const text = typeof params["text"] === "string" ? params["text"] : "";
        const submit = params["submit"] === true;
        await window.webContents.executeJavaScript(
          `(() => {
            const el = document.querySelector(${JSON.stringify(selector)});
            if (!el) throw new Error("element not found");
            if ("focus" in el) el.focus();
            if ("value" in el) el.value = ${JSON.stringify(text)};
            else el.textContent = text;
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
        const url = this.stringParam(params, "url");
        await this.loadBrowserUrl(window, url);
        return this.browserSnapshot(window);
      }
      case "search": {
        const query = this.stringParam(params, "query");
        const url = `https://html.duckduckgo.com/html/?q=${encodeURIComponent(query)}`;
        await this.loadBrowserUrl(window, url);
        return this.browserSnapshot(window);
      }
      default:
        throw new Error(`unsupported browser action: ${action}`);
    }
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
  if (!hostHeader) return true;
  if (hostHeader.startsWith("[::1]")) return true;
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

/** Create the loopback HTTP contract shared by Electron and the runtime-launched helper. */
export function createBrowserHostServer(host: BrowserHost, token: string): http.Server {
  return http.createServer((request, response) => {
    void (async () => {
      if (!isLoopbackHost(request.headers.host)) {
        sendJson(response, 403, { ok: false, error: "forbidden host" });
        return;
      }
      try {
        if (request.method !== "POST" || request.url !== "/command") {
          sendJson(response, 404, { ok: false, error: "not found" });
          return;
        }
        if (request.headers.authorization !== `Bearer ${token}`) {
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
        const result = await host.handle(action, params);
        sendJson(response, 200, { ok: true, result });
      } catch (error) {
        sendJson(response, 400, {
          ok: false,
          error: error instanceof Error ? error.message : String(error),
        });
      }
    })();
  });
}
