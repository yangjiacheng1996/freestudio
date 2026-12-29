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

  // Migrate the first-version single-session storage without sharing it afterward.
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

async function executeOnTab(tabId, func, args = []) {
  const results = await chrome.scripting.executeScript({
    target: { tabId },
    func,
    args,
  });
  return results[0]?.result;
}

async function captureScreenshot(tabId) {
  const target = { tabId };
  await chrome.debugger.attach(target, "1.0");
  try {
    const response = await chrome.debugger.sendCommand(target, "Page.captureScreenshot", {
      format: "png",
    });
    const data = response?.result?.data ?? response?.data;
    if (!data) throw new Error("screenshot response is empty");
    return { png_base64: data };
  } finally {
    await chrome.debugger.detach(target);
  }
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
      if (!originAllowed(params.url)) throw new Error("URL origin is not allowed");
      const tab = await chrome.tabs.create({ url: params.url, active: false });
      await ownTab(connection, tab.id);
      result = { tabId: String(tab.id), url: tab.url, title: tab.title };
    } else if (action === "tabs") {
      result = await listTabs(connection);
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
      result = await executeOnTab(tabId, clickPage, [params.selector]);
    } else if (action === "type") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      result = await executeOnTab(tabId, typePage, [params.selector, params.text || "", params.submit === true]);
    } else if (action === "scroll") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      result = await executeOnTab(tabId, scrollPage, [Number(params.delta_y) || 600]);
    } else if (action === "screenshot") {
      const tabId = Number(params.tabId);
      await getAllowedTab(tabId, connection);
      result = await captureScreenshot(tabId);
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
