import http from "node:http";
import path from "node:path";

import { BrowserWindow, ipcMain, WebContentsView, type WebContents } from "electron";

import { normalizeBrowserUrl } from "./browserUrl";

const CONTROLLER_HTML = `<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>freestudio 地址</title>
    <style>
      body { font-family: sans-serif; margin: 10px; color: #1f2937; }
      .row { display: flex; gap: 8px; }
      input { flex: 1; padding: 7px; box-sizing: border-box; }
      button { padding: 7px 16px; cursor: pointer; }
      #status { margin-top: 5px; color: #64748b; font-size: 12px; }
    </style>
  </head>
  <body>
    <div class="row">
      <input id="url" type="text" placeholder="输入网址，例如 www.baidu.com" aria-label="网址" />
      <button id="open" type="button">打开</button>
    </div>
    <div id="status" role="status">支持 http(s)，也可直接输入 www.example.com</div>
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

interface BrowserSessionView {
  window: BrowserWindow;
  page: WebContentsView;
  address: WebContentsView;
}

/** A session-scoped Electron Chromium host with an integrated address bar. */
export class BrowserHost {
  private readonly windows = new Map<string, BrowserSessionView>();
  private readonly controllerSessions = new Map<number, string>();

  private ensureSession(sessionId: string): BrowserSessionView {
    const existing = this.windows.get(sessionId);
    if (existing && !existing.window.isDestroyed()) {
      return existing;
    }

    const window = new BrowserWindow({
      width: 1100,
      height: 800,
      title: "freestudio 浏览器",
      autoHideMenuBar: true,
      webPreferences: {
        contextIsolation: true,
        sandbox: true,
        nodeIntegration: false,
        webviewTag: false,
      },
    });
    window.removeMenu();
    const address = new WebContentsView({
      webPreferences: {
        preload: path.join(__dirname, "browser_controller_preload.js"),
        contextIsolation: true,
        sandbox: true,
        nodeIntegration: false,
        webviewTag: false,
      },
    });
    const page = new WebContentsView({
      webPreferences: {
        contextIsolation: true,
        sandbox: true,
        nodeIntegration: false,
        webviewTag: false,
        partition: `persist:freestudio-agent-browser-${encodeURIComponent(sessionId)}`,
      },
    });
    window.contentView.addChildView(address);
    window.contentView.addChildView(page);

    const session: BrowserSessionView = { window, page, address };
    this.windows.set(sessionId, session);
    this.controllerSessions.set(address.webContents.id, sessionId);

    const layout = (): void => {
      const size = window.getContentSize();
      const width = size[0] ?? 0;
      const height = size[1] ?? 0;
      const addressHeight = 72;
      address.setBounds({ x: 0, y: 0, width, height: addressHeight });
      page.setBounds({
        x: 0,
        y: addressHeight,
        width,
        height: Math.max(0, height - addressHeight),
      });
    };
    layout();
    window.on("resize", layout);

    address.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
    page.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
    page.webContents.on("will-navigate", (event, url) => {
      if (url !== "about:blank" && !/^https?:/i.test(url)) {
        event.preventDefault();
      }
    });
    window.on("closed", () => {
      if (this.windows.get(sessionId) === session) {
        this.windows.delete(sessionId);
        this.controllerSessions.delete(address.webContents.id);
      }
    });

    void address.webContents.loadURL(
      `data:text/html;charset=utf-8,${encodeURIComponent(CONTROLLER_HTML)}`,
    );
    void page.webContents.loadURL("about:blank");
    return session;
  }

  ensureWindow(sessionId = "default"): BrowserWindow {
    return this.ensureSession(sessionId).window;
  }

  ensure(sessionId = "default"): BrowserWindow {
    const session = this.ensureSession(sessionId);
    session.window.show();
    session.window.focus();
    return session.window;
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
    for (const session of this.windows.values()) {
      if (!session.window.isDestroyed()) {
        session.window.close();
      }
    }
    this.windows.clear();
    this.controllerSessions.clear();
  }

  private stringParam(params: Record<string, unknown>, key: string): string {
    const value = params[key];
    if (typeof value !== "string" || !value) {
      throw new Error(`missing or invalid parameter: ${key}`);
    }
    return value;
  }

  private async loadBrowserUrl(webContents: WebContents, url: string): Promise<string> {
    const normalized = normalizeBrowserUrl(url);
    const parsed = new URL(normalized);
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
        webContents.removeListener("did-finish-load", onFinish);
        webContents.removeListener("did-fail-load", onFail);
        if (timeout !== undefined) {
          clearTimeout(timeout);
        }
      };
      timeout = setTimeout(() => {
        cleanup();
        reject(new Error("page load timeout"));
      }, 30_000);
      webContents.once("did-finish-load", onFinish);
      webContents.once("did-fail-load", onFail);
    });

    try {
      await Promise.all([webContents.loadURL(parsed.toString()), finished]);
    } finally {
      cleanup();
    }
    return parsed.toString();
  }

  private async browserSnapshot(webContents: WebContents): Promise<unknown> {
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
    return webContents.executeJavaScript(script, true);
  }

  async handle(action: string, params: Record<string, unknown>): Promise<unknown> {
    const sessionId =
      typeof params["sessionId"] === "string" && params["sessionId"]
        ? params["sessionId"]
        : "default";
    const session = this.ensureSession(sessionId);
    const page = session.page.webContents;
    switch (action) {
      case "ensure":
        this.ensure(sessionId);
        return { sessionId };
      case "open": {
        const url = this.stringParam(params, "url");
        const loadedUrl = await this.loadBrowserUrl(page, url);
        session.window.show();
        session.window.focus();
        return { url: loadedUrl, title: page.getTitle() };
      }
      case "snapshot":
        return this.browserSnapshot(page);
      case "click": {
        const selector = this.stringParam(params, "selector");
        await page.executeJavaScript(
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
        await page.executeJavaScript(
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
        await page.executeJavaScript(`window.scrollBy(0, ${Math.trunc(deltaY)})`, true);
        return { scrolled: deltaY };
      }
      case "screenshot": {
        const image = await page.capturePage();
        return { png_base64: image.toPNG().toString("base64") };
      }
      case "fetch": {
        const url = this.stringParam(params, "url");
        await this.loadBrowserUrl(page, url);
        return this.browserSnapshot(page);
      }
      case "search": {
        const query = this.stringParam(params, "query");
        const url = `https://html.duckduckgo.com/html/?q=${encodeURIComponent(query)}`;
        await this.loadBrowserUrl(page, url);
        return this.browserSnapshot(page);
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
