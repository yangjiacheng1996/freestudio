import http from "node:http";
import path from "node:path";
import { pathToFileURL } from "node:url";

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

interface ConsoleEntry {
  level: string;
  message: string;
  line: number;
  ts: string;
}

interface BrowserTab {
  tabId: string;
  view: WebContentsView;
  url: string;
  title: string;
  consoleLogs: ConsoleEntry[];
  traceStart: { startedAt: string; performanceStart: number } | null;
}

interface BrowserSessionView {
  window: BrowserWindow;
  address: WebContentsView;
  tabs: Map<string, BrowserTab>;
  activeTabId: string | null;
  nextTabId: number;
}

const MAX_CONSOLE_ENTRIES = 500;

/** A session-scoped Electron Chromium host with tabs and an integrated address bar. */
export class BrowserHost {
  private readonly windows = new Map<string, BrowserSessionView>();
  private readonly controllerSessions = new Map<number, string>();

  private layout(session: BrowserSessionView): void {
    const size = session.window.getContentSize();
    const width = size[0] ?? 0;
    const height = size[1] ?? 0;
    const addressHeight = 72;
    session.address.setBounds({ x: 0, y: 0, width, height: addressHeight });
    const active = session.activeTabId ? session.tabs.get(session.activeTabId) : undefined;
    if (active) {
      active.view.setBounds({
        x: 0,
        y: addressHeight,
        width,
        height: Math.max(0, height - addressHeight),
      });
    }
  }

  private attachConsoleLogs(tab: BrowserTab): void {
    const contents = tab.view.webContents;
    contents.on("console-message" as never, ((...args: unknown[]) => {
      let level = "info";
      let message = "";
      let line = 0;
      const first = args[0] as Record<string, unknown> | undefined;
      if (first && typeof first === "object" && "message" in first) {
        level = String(first.level ?? "info");
        message = String(first.message ?? "");
        line = Number(first.lineNumber ?? 0);
      } else {
        const rawLevel = args[1] as number | string | undefined;
        level = rawLevel === 2 ? "error" : rawLevel === 1 ? "warn" : "info";
        message = String(args[2] ?? "");
        line = Number(args[3] ?? 0);
      }
      tab.consoleLogs.push({
        level,
        message,
        line,
        ts: new Date().toISOString(),
      });
      if (tab.consoleLogs.length > MAX_CONSOLE_ENTRIES) {
        tab.consoleLogs.splice(0, tab.consoleLogs.length - MAX_CONSOLE_ENTRIES);
      }
    }) as never);
  }

  private activateTab(session: BrowserSessionView, tabId: string): void {
    const tab = session.tabs.get(tabId);
    if (!tab) {
      throw new Error(`unknown tab: ${tabId}`);
    }
    const previous = session.activeTabId ? session.tabs.get(session.activeTabId) : undefined;
    if (previous && previous.tabId !== tab.tabId) {
      try {
        session.window.contentView.removeChildView(previous.view);
      } catch {
        // The view may not be attached yet.
      }
    }
    if (!session.window.contentView.children.includes(tab.view)) {
      session.window.contentView.addChildView(tab.view);
    }
    session.activeTabId = tab.tabId;
    this.layout(session);
  }

  private createTab(
    session: BrowserSessionView,
    sessionId: string,
    initialUrl = "about:blank",
    activate = true,
  ): BrowserTab {
    const page = new WebContentsView({
      webPreferences: {
        contextIsolation: true,
        sandbox: true,
        nodeIntegration: false,
        webviewTag: false,
        partition: `persist:freestudio-agent-browser-${encodeURIComponent(sessionId)}`,
      },
    });
    const tabId = String(session.nextTabId++);
    const tab: BrowserTab = {
      tabId,
      view: page,
      url: initialUrl,
      title: "",
      consoleLogs: [],
      traceStart: null,
    };
    session.tabs.set(tabId, tab);
    this.attachConsoleLogs(tab);
    const contents = page.webContents;
    contents.setWindowOpenHandler(() => ({ action: "deny" }));
    contents.on("will-navigate", (event, url) => {
      if (url !== "about:blank" && !/^https?:/i.test(url)) {
        event.preventDefault();
      }
    });
    contents.on("page-title-updated", (_event, title) => {
      tab.title = title;
    });
    contents.on("did-navigate", (_event, url) => {
      tab.url = url;
    });
    contents.on("did-navigate-in-page", (_event, url) => {
      tab.url = url;
    });
    if (activate || session.activeTabId === null) {
      this.activateTab(session, tabId);
    }
    void contents.loadURL(initialUrl).catch(() => undefined);
    return tab;
  }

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
    const session: BrowserSessionView = {
      window,
      address,
      tabs: new Map(),
      activeTabId: null,
      nextTabId: 1,
    };
    window.contentView.addChildView(address);
    this.windows.set(sessionId, session);
    this.controllerSessions.set(address.webContents.id, sessionId);

    const relayout = (): void => this.layout(session);
    relayout();
    window.on("resize", relayout);
    address.webContents.setWindowOpenHandler(() => ({ action: "deny" }));

    window.on("closed", () => {
      if (this.windows.get(sessionId) === session) {
        this.windows.delete(sessionId);
        this.controllerSessions.delete(address.webContents.id);
        for (const tab of session.tabs.values()) {
          try {
            tab.view.webContents.close();
          } catch {
            // ignore already closed views
          }
        }
        session.tabs.clear();
      }
    });

    void address.webContents.loadURL(
      `data:text/html;charset=utf-8,${encodeURIComponent(CONTROLLER_HTML)}`,
    );
    this.createTab(session, sessionId, "about:blank", true);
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
        await this.handle("navigate", { url: url.trim(), sessionId });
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

  private targetTab(session: BrowserSessionView, params: Record<string, unknown>): BrowserTab {
    const requested = params["tabId"];
    const tabId =
      typeof requested === "string" && requested
        ? requested
        : session.activeTabId;
    if (!tabId) {
      throw new Error("no open tab in this session");
    }
    const tab = session.tabs.get(tabId);
    if (!tab) {
      throw new Error(`tab does not belong to this session: ${tabId}`);
    }
    this.activateTab(session, tabId);
    return tab;
  }

  private async loadBrowserUrl(
    webContents: WebContents,
    url: string,
    options: { allowFile?: boolean } = {},
  ): Promise<string> {
    const normalized = options.allowFile ? url : normalizeBrowserUrl(url);
    const parsed = new URL(normalized);
    if (options.allowFile && parsed.protocol !== "file:") {
      throw new Error("only workspace file URLs are allowed");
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

  private async withDebugger<T>(webContents: WebContents, fn: () => Promise<T>): Promise<T> {
    const debuggerApi = webContents.debugger;
    const alreadyAttached = debuggerApi.isAttached();
    if (!alreadyAttached) {
      debuggerApi.attach("1.3");
    }
    try {
      return await fn();
    } finally {
      if (!alreadyAttached && debuggerApi.isAttached()) {
        try {
          debuggerApi.detach();
        } catch {
          // ignore detach races
        }
      }
    }
  }

  private async evalJson(webContents: WebContents, expression: string): Promise<unknown> {
    const wrapped = `(async () => { return (${expression}); })()`;
    const value = await webContents.executeJavaScript(wrapped, true);
    if (value === undefined) {
      return null;
    }
    try {
      return JSON.parse(JSON.stringify(value));
    } catch {
      return String(value);
    }
  }

  private async downloadUrl(
    webContents: WebContents,
    url: string,
    savePath: string,
  ): Promise<unknown> {
    const normalized = normalizeBrowserUrl(url);
    return await new Promise<unknown>((resolve, reject) => {
      let settled = false;
      const timer = setTimeout(() => {
        if (!settled) {
          settled = true;
          reject(new Error("download timeout"));
        }
      }, 60_000);
      const session = webContents.session;
      const onWillDownload = (
        _event: unknown,
        item: {
          setSavePath: (target: string) => void;
          getFilename: () => string;
          getReceivedBytes: () => number;
          on: (event: string, listener: (...args: unknown[]) => void) => void;
          once: (event: string, listener: (...args: unknown[]) => void) => void;
        },
      ): void => {
        item.setSavePath(savePath);
        item.once("done", (...args: unknown[]) => {
          if (settled) return;
          settled = true;
          clearTimeout(timer);
          session.removeListener("will-download", onWillDownload as never);
          const state = String(args[1] ?? "");
          if (state === "completed") {
            resolve({
              ok: true,
              path: savePath,
              filename: item.getFilename(),
              bytes: item.getReceivedBytes(),
            });
          } else {
            reject(new Error(`download ${state}`));
          }
        });
      };
      session.on("will-download", onWillDownload as never);
      try {
        session.downloadURL(normalized);
      } catch (error) {
        settled = true;
        clearTimeout(timer);
        session.removeListener("will-download", onWillDownload as never);
        reject(error instanceof Error ? error : new Error(String(error)));
      }
    });
  }

  async handle(action: string, params: Record<string, unknown>): Promise<unknown> {
    const sessionId =
      typeof params["sessionId"] === "string" && params["sessionId"]
        ? params["sessionId"]
        : "default";
    const session = this.ensureSession(sessionId);
    switch (action) {
      case "ensure":
        this.ensure(sessionId);
        return { sessionId };
      case "open": {
        const url = typeof params["url"] === "string" && params["url"].trim()
          ? params["url"].trim()
          : null;
        const filePath =
          typeof params["path"] === "string" && params["path"].trim()
            ? params["path"].trim()
            : null;
        if (url && filePath) {
          throw new Error("open takes url or path, not both");
        }
        const existing = session.activeTabId ? session.tabs.get(session.activeTabId) : undefined;
        if (!url && !filePath) {
          const tab = existing ?? this.createTab(session, sessionId, "about:blank", true);
          if (!existing) {
            tab.url = "about:blank";
          }
          session.window.show();
          session.window.focus();
          return { tabId: tab.tabId, url: tab.url, title: tab.title };
        }
        const reuseBlank =
          existing &&
          existing.url === "about:blank" &&
          session.tabs.size === 1 &&
          existing.consoleLogs.length === 0;
        let tab: BrowserTab;
        if (reuseBlank && existing) {
          tab = existing;
        } else {
          tab = this.createTab(session, sessionId, "about:blank", true);
        }
        if (url) {
          const loadedUrl = await this.loadBrowserUrl(tab.view.webContents, url);
          tab.url = loadedUrl;
          tab.title = tab.view.webContents.getTitle();
        } else {
          const fileUrl = pathToFileURL(filePath as string).toString();
          const loadedUrl = await this.loadBrowserUrl(tab.view.webContents, fileUrl, {
            allowFile: true,
          });
          tab.url = loadedUrl;
          tab.title = tab.view.webContents.getTitle();
        }
        session.window.show();
        session.window.focus();
        return { tabId: tab.tabId, url: tab.url, title: tab.title };
      }
      case "navigate": {
        const url = this.stringParam(params, "url");
        const active = session.activeTabId ? session.tabs.get(session.activeTabId) : undefined;
        const tab =
          active && active.url === "about:blank"
            ? active
            : this.createTab(session, sessionId, "about:blank", true);
        const loadedUrl = await this.loadBrowserUrl(tab.view.webContents, url);
        tab.url = loadedUrl;
        tab.title = tab.view.webContents.getTitle();
        return { tabId: tab.tabId, url: loadedUrl, title: tab.title };
      }
      case "tabs": {
        const op = String(params["op"] || "list");
        if (op === "list") {
          return Array.from(session.tabs.values()).map((tab) => ({
            tabId: tab.tabId,
            url: tab.url,
            title: tab.title,
            active: tab.tabId === session.activeTabId,
          }));
        }
        if (op === "new") {
          const url = typeof params["url"] === "string" ? params["url"] : "about:blank";
          if (url !== "about:blank") {
            if (!/^https?:/i.test(url)) {
              throw new Error("only http(s) URLs are allowed");
            }
          }
          const tab = this.createTab(session, sessionId, "about:blank", true);
          if (url !== "about:blank") {
            const loadedUrl = await this.loadBrowserUrl(tab.view.webContents, url);
            tab.url = loadedUrl;
          }
          tab.title = tab.view.webContents.getTitle();
          return { tabId: tab.tabId, url: tab.url, title: tab.title };
        }
        if (op === "select") {
          const tabId = this.stringParam(params, "tabId");
          const tab = session.tabs.get(tabId);
          if (!tab) throw new Error(`unknown tab: ${tabId}`);
          this.activateTab(session, tabId);
          return { tabId, url: tab.url, title: tab.title };
        }
        if (op === "close") {
          const tabId = this.stringParam(params, "tabId");
          const tab = session.tabs.get(tabId);
          if (!tab) throw new Error(`unknown tab: ${tabId}`);
          session.tabs.delete(tabId);
          try {
            session.window.contentView.removeChildView(tab.view);
          } catch {
            // ignore
          }
          try {
            tab.view.webContents.close();
          } catch {
            // ignore
          }
          if (session.activeTabId === tabId) {
            const next = session.tabs.values().next().value as BrowserTab | undefined;
            if (next) {
              this.activateTab(session, next.tabId);
            } else {
              const replacement = this.createTab(session, sessionId, "about:blank", true);
              return { tabId: replacement.tabId, closed: tabId, url: replacement.url, title: "" };
            }
          }
          return { tabId: session.activeTabId, closed: tabId };
        }
        throw new Error(`unsupported tabs op: ${op}`);
      }
      case "snapshot": {
        const tab = this.targetTab(session, params);
        const result = (await this.browserSnapshot(tab.view.webContents)) as Record<string, unknown>;
        return { ...result, tabId: tab.tabId, url: tab.url, title: tab.title };
      }
      case "click": {
        const tab = this.targetTab(session, params);
        const selector = this.stringParam(params, "selector");
        await tab.view.webContents.executeJavaScript(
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
        return { clicked: true, selector, tabId: tab.tabId };
      }
      case "type": {
        const tab = this.targetTab(session, params);
        const selector = this.stringParam(params, "selector");
        const text = typeof params["text"] === "string" ? params["text"] : "";
        const submit = params["submit"] === true;
        await tab.view.webContents.executeJavaScript(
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
        return { typed: true, selector, tabId: tab.tabId };
      }
      case "scroll": {
        const tab = this.targetTab(session, params);
        const deltaY = typeof params["delta_y"] === "number" ? params["delta_y"] : 600;
        await tab.view.webContents.executeJavaScript(`window.scrollBy(0, ${Math.trunc(deltaY)})`, true);
        return { scrolled: deltaY, tabId: tab.tabId };
      }
      case "screenshot": {
        const tab = this.targetTab(session, params);
        const image = await tab.view.webContents.capturePage();
        return { png_base64: image.toPNG().toString("base64"), tabId: tab.tabId };
      }
      case "find": {
        const tab = this.targetTab(session, params);
        const text = this.stringParam(params, "text");
        const caseSensitive = params["case_sensitive"] === true;
        const result = await tab.view.webContents.executeJavaScript(
          `(() => {
            const needle = ${JSON.stringify(text)};
            const hay = document.body ? (document.body.innerText || "") : "";
            const source = ${caseSensitive ? "hay" : "hay.toLowerCase()"};
            const target = ${caseSensitive ? "needle" : "needle.toLowerCase()"};
            const snippets = [];
            let index = 0;
            let count = 0;
            while (target && (index = source.indexOf(target, index)) !== -1) {
              count += 1;
              if (snippets.length < 20) {
                snippets.push(hay.slice(Math.max(0, index - 60), Math.min(hay.length, index + needle.length + 60)).replace(/\\s+/g, " ").trim());
              }
              index += Math.max(1, target.length);
            }
            return { text: needle, count, snippets };
          })()`,
          true,
        );
        return { ...(result as Record<string, unknown>), tabId: tab.tabId };
      }
      case "wait": {
        const tab = this.targetTab(session, params);
        const selector = typeof params["selector"] === "string" ? params["selector"] : null;
        const text = typeof params["text"] === "string" ? params["text"] : null;
        const timeoutMs = Math.min(60_000, Math.max(0, Number(params["timeout_ms"]) || 5000));
        const result = await tab.view.webContents.executeJavaScript(
          `(async () => {
            const selector = ${JSON.stringify(selector)};
            const text = ${JSON.stringify(text)};
            const deadline = Date.now() + ${timeoutMs};
            while (Date.now() <= deadline) {
              const selectorOk = selector ? Boolean(document.querySelector(selector)) : true;
              const textOk = text ? (document.body && (document.body.innerText || "").includes(text)) : true;
              if (selectorOk && textOk) return { found: true, selector, text };
              await new Promise((resolve) => setTimeout(resolve, 100));
            }
            return { found: false, selector, text, timeout: true };
          })()`,
          true,
        );
        return { ...(result as Record<string, unknown>), tabId: tab.tabId };
      }
      case "evaluate": {
        const tab = this.targetTab(session, params);
        const expression = this.stringParam(params, "expression");
        const result = await this.evalJson(tab.view.webContents, expression);
        return { result, tabId: tab.tabId };
      }
      case "console": {
        const tab = this.targetTab(session, params);
        const limit = Math.min(500, Math.max(1, Number(params["limit"]) || 50));
        const messages = tab.consoleLogs.slice(-limit);
        if (params["clear"] === true) {
          tab.consoleLogs.length = 0;
        }
        return { tabId: tab.tabId, messages };
      }
      case "network": {
        const tab = this.targetTab(session, params);
        const limit = Math.min(500, Math.max(1, Number(params["limit"]) || 50));
        const clear = params["clear"] === true;
        const entries = await tab.view.webContents.executeJavaScript(
          `(() => {
            const entries = performance.getEntriesByType("resource").map((entry) => ({
              name: entry.name,
              initiatorType: entry.initiatorType,
              duration: Math.round(entry.duration * 100) / 100,
              transferSize: entry.transferSize || 0,
              startTime: Math.round(entry.startTime * 100) / 100,
            }));
            if (${clear ? "true" : "false"}) performance.clearResourceTimings();
            return entries.slice(-${limit});
          })()`,
          true,
        );
        return { tabId: tab.tabId, entries };
      }
      case "upload": {
        const tab = this.targetTab(session, params);
        const selector = this.stringParam(params, "selector");
        const filesRaw = params["paths"];
        const files = Array.isArray(filesRaw)
          ? filesRaw.filter((item): item is string => typeof item === "string" && item.length > 0)
          : [];
        if (files.length === 0) throw new Error("paths must contain at least one file");
        await this.withDebugger(tab.view.webContents, async () => {
          const dbg = tab.view.webContents.debugger;
          await dbg.sendCommand("DOM.enable");
          const doc = (await dbg.sendCommand("DOM.getDocument", { depth: -1 })) as {
            root?: { nodeId?: number };
          };
          const rootId = doc.root?.nodeId;
          if (typeof rootId !== "number") throw new Error("DOM root unavailable");
          const found = (await dbg.sendCommand("DOM.querySelector", {
            nodeId: rootId,
            selector,
          })) as { nodeId?: number };
          const nodeId = found.nodeId;
          if (!nodeId) throw new Error("element not found");
          await dbg.sendCommand("DOM.setFileInputFiles", { nodeId, files });
        });
        return { uploaded: true, selector, count: files.length, tabId: tab.tabId };
      }
      case "download": {
        const tab = this.targetTab(session, params);
        const url = this.stringParam(params, "url");
        const savePath = this.stringParam(params, "path");
        const result = await this.downloadUrl(tab.view.webContents, url, savePath);
        return { ...(result as Record<string, unknown>), tabId: tab.tabId };
      }
      case "trace": {
        const tab = this.targetTab(session, params);
        const op = String(params["op"] || "stop");
        if (op === "start") {
          tab.traceStart = { startedAt: new Date().toISOString(), performanceStart: Date.now() };
          return { started: true, startedAt: tab.traceStart.startedAt, tabId: tab.tabId };
        }
        const started = tab.traceStart;
        tab.traceStart = null;
        const metrics = await tab.view.webContents.executeJavaScript(
          `(() => {
            const nav = performance.getEntriesByType("navigation")[0];
            const resources = performance.getEntriesByType("resource");
            return {
              url: location.href,
              title: document.title,
              navigation: nav ? {
                duration: Math.round(nav.duration * 100) / 100,
                domContentLoaded: Math.round(nav.domContentLoadedEventEnd * 100) / 100,
                loadEventEnd: Math.round(nav.loadEventEnd * 100) / 100,
                transferSize: nav.transferSize || 0,
              } : null,
              resourceCount: resources.length,
              resources: resources.slice(-100).map((entry) => ({
                name: entry.name,
                initiatorType: entry.initiatorType,
                duration: Math.round(entry.duration * 100) / 100,
                transferSize: entry.transferSize || 0,
              })),
              memory: performance.memory ? {
                usedJSHeapSize: performance.memory.usedJSHeapSize,
                totalJSHeapSize: performance.memory.totalJSHeapSize,
              } : null,
            };
          })()`,
          true,
        );
        const stoppedAt = new Date().toISOString();
        return {
          tabId: tab.tabId,
          startedAt: started?.startedAt ?? null,
          stoppedAt,
          durationMs: started ? Math.max(0, Date.now() - started.performanceStart) : null,
          metrics,
        };
      }
      case "fetch": {
        const url = this.stringParam(params, "url");
        const link = session.activeTabId ? session.tabs.get(session.activeTabId) : undefined;
        const tab = link ?? this.createTab(session, sessionId, "about:blank", true);
        await this.loadBrowserUrl(tab.view.webContents, url);
        const result = (await this.browserSnapshot(tab.view.webContents)) as Record<string, unknown>;
        return { ...result, tabId: tab.tabId };
      }
      case "search": {
        const query = this.stringParam(params, "query");
        const url = `https://html.duckduckgo.com/html/?q=${encodeURIComponent(query)}`;
        const tab = this.createTab(session, sessionId, "about:blank", true);
        await this.loadBrowserUrl(tab.view.webContents, url);
        const result = (await this.browserSnapshot(tab.view.webContents)) as Record<string, unknown>;
        return { ...result, tabId: tab.tabId };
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
