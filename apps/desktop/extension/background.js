const DEFAULT_ORIGINS = [
  "http://127.0.0.1/*",
  "http://localhost/*",
  "https://html.duckduckgo.com/*",
];

const config = {
  bridgeUrl: "",
  allowedOrigins: DEFAULT_ORIGINS,
  connections: {},
};

const debuggerState = new Map();
const traceStarts = new Map();

function stateForTab(tabId) {
  const key = String(tabId);
  let state = debuggerState.get(key);
  if (!state) {
    state = { attached: false, logs: [], requests: new Map(), nextRequestId: 1 };
    debuggerState.set(key, state);
  }
  return state;
}

async function loadConfig() {
  const stored = await chrome.storage.local.get([
    "bridgeUrl",
    "allowedOrigins",
    "connections",
    "token",
    "clientId",
    "sessionId",
    "browserInstanceId",
    "ownedTabIds",
  ]);
  config.bridgeUrl = stored.bridgeUrl || "";
  config.allowedOrigins = Array.isArray(stored.allowedOrigins) && stored.allowedOrigins.length > 0
    ? stored.allowedOrigins
    : DEFAULT_ORIGINS;
  config.connections = stored.connections && typeof stored.connections === "object"
    ? stored.connections
    : {};

  if (
    Object.keys(config.connections).length === 0 &&
    stored.token &&
    stored.sessionId
  ) {
    config.connections[stored.sessionId] = {
      bridgeUrl: stored.bridgeUrl || "",
      token: stored.token,
      clientId: stored.clientId || crypto.randomUUID(),
      browserInstanceId: stored.browserInstanceId || "",
      ownedTabIds: Array.isArray(stored.ownedTabIds) ? stored.ownedTabIds : [],
    };
  }

  for (const [sessionId, connection] of Object.entries(config.connections)) {
    connection.sessionId = sessionId;
    connection.clientId = connection.clientId || crypto.randomUUID();
    connection.ownedTabIds = Array.isArray(connection.ownedTabIds)
      ? connection.ownedTabIds
      : [];
    connection.bridgeUrl = connection.bridgeUrl || config.bridgeUrl;
  }
  await chrome.storage.local.set({ connections: config.connections });
}

function originAllowed(rawUrl) {
  let url;
  try {
    url = new URL(rawUrl);
  } catch {
    return false;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    return false;
  }
  return config.allowedOrigins.some((pattern) => {
    const wildcard = pattern.endsWith("/*");
    const base = wildcard ? pattern.slice(0, -2) : pattern;
    let expected;
    try {
      expected = new URL(base);
    } catch {
      return false;
    }
    if (expected.protocol !== url.protocol || expected.hostname !== url.hostname) {
      return false;
    }
    return wildcard || expected.port === url.port;
  });
}

function connectionFor(sessionId) {
  const connection = config.connections[sessionId];
  if (!connection) throw new Error("session is not paired");
  return connection;
}

async function getAllowedTab(tabId, connection) {
  const tab = await chrome.tabs.get(Number(tabId));
  if (
    !connection.ownedTabIds.includes(String(tab.id)) ||
    !tab.url ||
    !originAllowed(tab.url)
  ) {
    throw new Error("tab does not belong to this session or origin is not allowed");
  }
  return tab;
}

async function ownTab(connection, tabId) {
  const id = String(tabId);
  if (!connection.ownedTabIds.includes(id)) {
    connection.ownedTabIds.push(id);
    await chrome.storage.local.set({ connections: config.connections });
  }
}

async function releaseTab(connection, tabId) {
  const id = String(tabId);
  connection.ownedTabIds = connection.ownedTabIds.filter((item) => item !== id);
  await chrome.storage.local.set({ connections: config.connections });
}

function snapshotPage() {
  const text = (document.body && document.body.innerText ? document.body.innerText : "").slice(0, 20000);
  const elements = [];
  const nodes = document.querySelectorAll("a,button,input,textarea,select,[role='button']");
  let ref = 1;
  for (const node of nodes) {
    if (elements.length >= 200) break;
    const rect = node.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) continue;
    const marker = String(ref++);
    node.setAttribute("data-freestudio-ref", marker);
    let label = "";
    if (node instanceof HTMLInputElement || node instanceof HTMLTextAreaElement || node instanceof HTMLSelectElement) {
      label = node.value || node.getAttribute("placeholder") || node.getAttribute("aria-label") || "";
    } else {
      label = node.innerText || node.getAttribute("aria-label") || "";
    }
    elements.push({
      ref: marker,
      selector: `[data-freestudio-ref="${marker}"]`,
      tag: node.tagName.toLowerCase(),
      type: node.getAttribute("type") || "",
      text: String(label).replace(/\s+/g, " ").trim().slice(0, 160),
    });
  }
  return { url: location.href, title: document.title, text, elements };
}

function clickPage(selector) {
  const element = document.querySelector(selector);
  if (!element) throw new Error("element not found");
  element.scrollIntoView({ block: "center" });
  if (typeof element.click === "function") element.click();
  else element.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  return true;
}

function typePage(selector, text, submit) {
  const element = document.querySelector(selector);
  if (!element) throw new Error("element not found");
  if ("focus" in element) element.focus();
  if ("value" in element) element.value = text;
  else element.textContent = text;
  element.dispatchEvent(new Event("input", { bubbles: true }));
  element.dispatchEvent(new Event("change", { bubbles: true }));
  if (submit) {
    if (element.form && typeof element.form.requestSubmit === "function") element.form.requestSubmit();
    else element.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  }
  return true;
}

function scrollPage(deltaY) {
  window.scrollBy(0, deltaY);
  return true;
}

function findPage(text, caseSensitive) {
  const hay = document.body ? (document.body.innerText || "") : "";
  const source = caseSensitive ? hay : hay.toLowerCase();
  const target = caseSensitive ? text : text.toLowerCase();
  const snippets = [];
  let index = 0;
  let count = 0;
  while (target && (index = source.indexOf(target, index)) !== -1) {
    count += 1;
    if (snippets.length < 20) {
      snippets.push(
        hay
          .slice(Math.max(0, index - 60), Math.min(hay.length, index + text.length + 60))
          .replace(/\s+/g, " ")
          .trim(),
      );
    }
    index += Math.max(1, target.length);
  }
  return { text, count, snippets };
}

async function waitPage(selector, text, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() <= deadline) {
    const selectorOk = selector ? Boolean(document.querySelector(selector)) : true;
    const textOk = text ? (document.body && (document.body.innerText || "").includes(text)) : true;
    if (selectorOk && textOk) return { found: true, selector, text };
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  return { found: false, selector, text, timeout: true };
}

function networkPage(limit, clear) {
  const entries = performance.getEntriesByType("resource").map((entry) => ({
    name: entry.name,
    initiatorType: entry.initiatorType,
    duration: Math.round(entry.duration * 100) / 100,
    transferSize: entry.transferSize || 0,
    startTime: Math.round(entry.startTime * 100) / 100,
  }));
  if (clear) performance.clearResourceTimings();
  return entries.slice(-limit);
}

function tracePage() {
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
  };
}

async function executeOnTab(tabId, func, args = []) {
  const results = await chrome.scripting.executeScript({
    target: { tabId },
    func,
    args,
  });
  return results[0]?.result;
}

async function ensureDebugger(tabId) {
  const key = String(tabId);
  const state = stateForTab(key);
  if (!state.attached) {
    await chrome.debugger.attach({ tabId }, "1.3");
    state.attached = true;
    await chrome.debugger.sendCommand({ tabId }, "Runtime.enable");
    await chrome.debugger.sendCommand({ tabId }, "Log.enable");
    await chrome.debugger.sendCommand({ tabId }, "Network.enable");
    await chrome.debugger.sendCommand({ tabId }, "DOM.enable");
  }
  return state;
}

async function captureScreenshot(tabId) {
  await ensureDebugger(tabId);
  const response = await chrome.debugger.sendCommand({ tabId }, "Page.captureScreenshot", {
    format: "png",
  });
  const data = response?.result?.data ?? response?.data;
  if (!data) throw new Error("screenshot response is empty");
  return { png_base64: data };
}

async function evaluateExpression(tabId, expression) {
  await ensureDebugger(tabId);
  const response = await chrome.debugger.sendCommand({ tabId }, "Runtime.evaluate", {
    expression,
    awaitPromise: true,
    returnByValue: true,
  });
  const payload = response?.result ?? response;
  if (payload?.exceptionDetails) {
    const description =
      payload.exceptionDetails.exception?.description ||
      payload.exceptionDetails.text ||
      "evaluation failed";
    throw new Error(description);
  }
  if (payload && Object.prototype.hasOwnProperty.call(payload, "value")) {
    return payload.value;
  }
  return payload?.result?.value ?? null;
}

async function uploadFiles(tabId, selector, paths) {
  await ensureDebugger(tabId);
  const doc = await chrome.debugger.sendCommand({ tabId }, "DOM.getDocument", { depth: -1 });
  const rootId = doc?.root?.nodeId;
  if (typeof rootId !== "number") throw new Error("DOM root unavailable");
  const found = await chrome.debugger.sendCommand({ tabId }, "DOM.querySelector", {
    nodeId: rootId,
    selector,
  });
  const nodeId = found?.nodeId;
  if (!nodeId) throw new Error("element not found");
  await chrome.debugger.sendCommand({ tabId }, "DOM.setFileInputFiles", { nodeId, files: paths });
  return { uploaded: true, selector, count: paths.length };
}

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  const chunkSize = 0x8000;
  let binary = "";
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

async function downloadInBackground(url) {
  if (!/^https?:/i.test(url)) throw new Error("only http(s) URLs are allowed");
  const response = await fetch(url);
  if (!response.ok) throw new Error(`HTTP ${response.status} downloading ${url}`);
  const buffer = await response.arrayBuffer();
  if (buffer.byteLength > 20 * 1024 * 1024) throw new Error("download exceeds 20MB limit");
  return {
    ok: true,
    base64: arrayBufferToBase64(buffer),
    bytes: buffer.byteLength,
    content_type: response.headers.get("content-type") || "",
  };
}

async function listTabs(connection) {
  const tabs = await chrome.tabs.query({});
  return tabs
    .filter((tab) => connection.ownedTabIds.includes(String(tab.id)))
    .map((tab) => ({
      tabId: String(tab.id),
      url: tab.url || "",
      title: tab.title || "",
      active: Boolean(tab.active),
      allowed: Boolean(tab.url && originAllowed(tab.url)),
    }));
}

async function postResult(connection, id, ok, result, error) {
  if (!connection.bridgeUrl || !connection.token) return;
  try {
    await fetch(`${connection.bridgeUrl}/browser-bridge/result`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${connection.token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        id,
        ok,
        result,
        error,
        sessionId: connection.sessionId,
      }),
    });
  } catch {
    // The bridge may be offline; the next poll will retry later actions.
  }
}

async function executeAction(request, connection, report = true) {
  const { id, action, params = {} } = request;
  try {
    if (request.sessionId && request.sessionId !== connection.sessionId) {
      throw new Error("task session does not match extension connection");
    }
    if (
      request.browserInstanceId &&
      connection.browserInstanceId &&
      request.browserInstanceId !== connection.browserInstanceId
    ) {
      throw new Error("task browser instance does not match extension connection");
    }
    let result;
    if (action === "open") {
      const url = typeof params.url === "string" && params.url ? params.url : "about:blank";
      if (url !== "about:blank" && !originAllowed(url)) {
        throw new Error("URL origin is not allowed");
      }
      const tab = await chrome.tabs.create({ url, active: false });
      await ownTab(connection, tab.id);
      result = { tabId: String(tab.id), url: tab.url || url, title: tab.title || "" };
    } else if (action === "tabs") {
      const op = String(params.op || "list");
      if (op === "list") {
        result = await listTabs(connection);
      } else if (op === "new") {
        const url = typeof params.url === "string" && params.url ? params.url : "about:blank";
        if (url !== "about:blank" && !originAllowed(url)) throw new Error("URL origin is not allowed");
        const tab = await chrome.tabs.create({ url, active: true });
        await ownTab(connection, tab.id);
        result = { tabId: String(tab.id), url: tab.url || url, title: tab.title || "" };
      } else if (op === "select") {
        const tabId = Number(params.tabId);
        const tab = await getAllowedTab(tabId, connection);
        await chrome.tabs.update(tabId, { active: true });
        result = { tabId: String(tab.id), url: tab.url, title: tab.title };
      } else if (op === "close") {
        const tabId = Number(params.tabId);
        const tab = await getAllowedTab(tabId, connection);
        await chrome.tabs.remove(tabId);
        await releaseTab(connection, String(tab.id));
        try {
          await chrome.debugger.detach({ tabId });
        } catch {
          // ignore if it was not attached
        }
        debuggerState.delete(String(tab.id));
        traceStarts.delete(String(tab.id));
        result = { tabId: String(tab.id), closed: true };
      } else {
        throw new Error(`unsupported tabs op: ${op}`);
      }
    } else if (action === "snapshot") {
      const tabId = Number(params.tabId);
      const tab = await getAllowedTab(tabId, connection);
      result = await executeOnTab(tabId, snapshotPage);
      result.url = tab.url;
      result.title = tab.title;
      result.tabId = String(tab.id);
    } else if (action === "click") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      result = { clicked: await executeOnTab(tabId, clickPage, [params.selector]), tabId: String(tabId) };
    } else if (action === "type") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      result = {
        typed: await executeOnTab(tabId, typePage, [params.selector, params.text || "", params.submit === true]),
        tabId: String(tabId),
      };
    } else if (action === "scroll") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      result = {
        scrolled: await executeOnTab(tabId, scrollPage, [Number(params.delta_y) || 600]),
        tabId: String(tabId),
      };
    } else if (action === "screenshot") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      result = { ...(await captureScreenshot(tabId)), tabId: String(tabId) };
    } else if (action === "find") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      result = {
        ...(await executeOnTab(tabId, findPage, [params.text || "", params.case_sensitive === true])),
        tabId: String(tabId),
      };
    } else if (action === "wait") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      const timeoutMs = Math.min(60000, Math.max(0, Number(params.timeout_ms) || 5000));
      result = {
        ...(await executeOnTab(tabId, waitPage, [params.selector || null, params.text || null, timeoutMs])),
        tabId: String(tabId),
      };
    } else if (action === "evaluate") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      result = { result: await evaluateExpression(tabId, params.expression || ""), tabId: String(tabId) };
    } else if (action === "console") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      const state = await ensureDebugger(tabId);
      const limit = Math.min(500, Math.max(1, Number(params.limit) || 50));
      const messages = state.logs.slice(-limit);
      if (params.clear === true) state.logs.length = 0;
      result = { tabId: String(tabId), messages };
    } else if (action === "network") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      const state = await ensureDebugger(tabId);
      const limit = Math.min(500, Math.max(1, Number(params.limit) || 50));
      const entries = Array.from(state.requests.values()).slice(-limit);
      if (params.clear === true) state.requests.clear();
      if (entries.length === 0) {
        result = {
          tabId: String(tabId),
          entries: await executeOnTab(tabId, networkPage, [limit, params.clear === true]),
        };
      } else {
        result = { tabId: String(tabId), entries };
      }
    } else if (action === "upload") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      const paths = Array.isArray(params.paths)
        ? params.paths.filter((item) => typeof item === "string" && item)
        : [];
      if (paths.length === 0) throw new Error("paths must contain at least one file");
      result = { ...(await uploadFiles(tabId, params.selector, paths)), tabId: String(tabId) };
    } else if (action === "download") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      result = { ...(await downloadInBackground(params.url)), tabId: String(tabId) };
    } else if (action === "trace") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      const key = String(tabId);
      const op = String(params.op || "stop");
      if (op === "start") {
        traceStarts.set(key, Date.now());
        result = { started: true, startedAt: new Date().toISOString(), tabId: key };
      } else {
        const startedAtMs = traceStarts.get(key) || null;
        traceStarts.delete(key);
        const metrics = await executeOnTab(tabId, tracePage);
        result = {
          tabId: key,
          startedAt: startedAtMs ? new Date(startedAtMs).toISOString() : null,
          stoppedAt: new Date().toISOString(),
          durationMs: startedAtMs ? Date.now() - startedAtMs : null,
          metrics,
        };
      }
    } else if (action === "fetch" || action === "search") {
      const url = action === "search"
        ? `https://html.duckduckgo.com/html/?q=${encodeURIComponent(params.query || "")}`
        : params.url;
      if (!originAllowed(url)) throw new Error("URL origin is not allowed");
      const tab = await chrome.tabs.create({ url, active: false });
      await ownTab(connection, tab.id);
      result = await executeOnTab(tab.id, snapshotPage);
      result.url = tab.url;
      result.title = tab.title;
      result.tabId = String(tab.id);
    } else {
      throw new Error(`unsupported browser action: ${action}`);
    }
    if (report) await postResult(connection, id, true, result);
    return result;
  } catch (error) {
    if (report) await postResult(connection, id, false, undefined, error instanceof Error ? error.message : String(error));
    throw error;
  }
}

chrome.debugger.onEvent.addListener((source, method, params) => {
  if (!source.tabId) return;
  const state = stateForTab(source.tabId);
  if (method === "Runtime.consoleAPICalled") {
    const message = (params.args || [])
      .map((arg) => {
        if (arg && typeof arg === "object") {
          if ("value" in arg) return String(arg.value);
          if ("description" in arg) return String(arg.description);
        }
        return "";
      })
      .join(" ");
    state.logs.push({
      level: String(params.type || "log"),
      message,
      ts: new Date().toISOString(),
    });
    if (state.logs.length > 500) state.logs.splice(0, state.logs.length - 500);
  } else if (method === "Log.entryAdded") {
    const entry = params.entry || {};
    state.logs.push({
      level: String(entry.level || "info"),
      message: String(entry.text || ""),
      ts: entry.timestamp ? new Date(entry.timestamp * 1000).toISOString() : new Date().toISOString(),
    });
    if (state.logs.length > 500) state.logs.splice(0, state.logs.length - 500);
  } else if (method === "Network.requestWillBeSent") {
    const request = params.request || {};
    const id = String(params.requestId || state.nextRequestId++);
    state.requests.set(id, {
      requestId: id,
      url: String(request.url || ""),
      method: String(request.method || "GET"),
      type: String(params.type || ""),
      status: null,
      ts: new Date().toISOString(),
    });
    if (state.requests.size > 500) {
      const oldest = state.requests.keys().next().value;
      if (oldest !== undefined) state.requests.delete(oldest);
    }
  } else if (method === "Network.responseReceived") {
    const id = String(params.requestId || "");
    const request = state.requests.get(id);
    if (request) {
      request.status = params.response?.status ?? null;
      request.mimeType = params.response?.mimeType || "";
    }
  }
});

chrome.debugger.onDetach.addListener((source) => {
  if (!source.tabId) return;
  const state = debuggerState.get(String(source.tabId));
  if (state) state.attached = false;
});

chrome.tabs.onRemoved.addListener((tabId) => {
  debuggerState.delete(String(tabId));
  traceStarts.delete(String(tabId));
});

async function pollConnection(connection) {
  const response = await fetch(`${connection.bridgeUrl}/browser-bridge/poll`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${connection.token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ clientId: connection.clientId }),
  });
  if (!response.ok) return;
  const payload = await response.json();
  const request = payload.result;
  if (request && request.action) {
    await executeAction(request, connection);
  }
}

let polling = false;
async function poll() {
  if (polling) return;
  polling = true;
  try {
    for (const connection of Object.values(config.connections)) {
      try {
        await pollConnection(connection);
      } catch {
        // Ignore transient bridge failures; polling resumes on the next interval.
      }
    }
  } finally {
    polling = false;
  }
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message.type === "listConnections") {
    sendResponse(
      Object.values(config.connections).map((connection) => ({
        sessionId: connection.sessionId,
        browserInstanceId: connection.browserInstanceId,
      })),
    );
    return false;
  }
  if (message.type === "listTabs") {
    try {
      const connection = connectionFor(message.sessionId);
      listTabs(connection).then(sendResponse).catch((error) => sendResponse({ error: error.message }));
    } catch (error) {
      sendResponse({ error: error.message });
    }
    return true;
  }
  if (message.type === "open") {
    try {
      const connection = connectionFor(message.sessionId);
      executeAction(
        {
          id: `popup-open-${connection.sessionId}`,
          action: "open",
          params: { url: message.url },
          sessionId: connection.sessionId,
          browserInstanceId: connection.browserInstanceId,
        },
        connection,
        false,
      ).then(sendResponse).catch((error) => sendResponse({ error: error.message }));
    } catch (error) {
      sendResponse({ error: error.message });
    }
    return true;
  }
  if (message.type === "snapshot" || message.type === "screenshot") {
    try {
      const connection = connectionFor(message.sessionId);
      executeAction(
        {
          id: `popup-${connection.sessionId}-${message.type}`,
          action: message.type,
          params: { tabId: message.tabId },
          sessionId: connection.sessionId,
          browserInstanceId: connection.browserInstanceId,
        },
        connection,
        false,
      ).then(sendResponse).catch((error) => sendResponse({ error: error.message }));
    } catch (error) {
      sendResponse({ error: error.message });
    }
    return true;
  }
  return false;
});

chrome.storage.onChanged.addListener((changes) => {
  if (changes.bridgeUrl) config.bridgeUrl = changes.bridgeUrl.newValue || "";
  if (changes.allowedOrigins) config.allowedOrigins = changes.allowedOrigins.newValue || DEFAULT_ORIGINS;
  if (changes.connections) config.connections = changes.connections.newValue || {};
});

chrome.alarms.create("freestudio-poll", { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener(() => void poll());

loadConfig().then(() => {
  setInterval(poll, 500);
  void poll();
});
