const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function loadBackground() {
  let listener;
  const connections = {
    ses_a: {
      bridgeUrl: "http://127.0.0.1:20001",
      token: "token-a",
      clientId: "client-a",
      browserInstanceId: "browser-a",
      ownedTabIds: ["1"],
    },
    ses_b: {
      bridgeUrl: "http://127.0.0.1:20001",
      token: "token-b",
      clientId: "client-b",
      browserInstanceId: "browser-b",
      ownedTabIds: ["2"],
    },
  };
  const chrome = {
    storage: {
      local: {
        get: async () => ({ connections }),
        set: async () => {},
      },
      onChanged: { addListener: () => {} },
    },
    runtime: { onMessage: { addListener: (callback) => { listener = callback; } } },
    alarms: { create: () => {}, onAlarm: { addListener: () => {} } },
    debugger: {
      onEvent: { addListener: () => {} },
      onDetach: { addListener: () => {} },
    },
    tabs: {
      onRemoved: { addListener: () => {} },
      query: async () => [
        { id: 1, url: "http://localhost:5173/a", title: "A", active: true },
        { id: 2, url: "http://localhost:5173/b", title: "B", active: false },
        { id: 3, url: "http://localhost:5173/new", title: "New", active: false },
      ],
      get: async (id) => ({
        id,
        url: `http://localhost:5173/${id === 1 ? "a" : "b"}`,
        title: id === 1 ? "A" : "B",
      }),
      create: async ({ url }) => ({ id: 3, url, title: "New" }),
    },
  };
  const context = {
    chrome,
    crypto: { randomUUID: () => "generated-client" },
    fetch: async () => ({ ok: false }),
    setInterval: () => {},
    URL,
    console,
  };
  const filename = path.join(__dirname, "../extension/background.js");
  vm.runInNewContext(fs.readFileSync(filename, "utf8"), context, { filename });
  return { listener, context };
}

function message(listener, payload) {
  return new Promise((resolve) => listener(payload, {}, resolve));
}

test("extension lists and rejects tabs owned by another session", async () => {
  const { listener } = loadBackground();
  await new Promise((resolve) => setImmediate(resolve));

  const tabsA = await message(listener, { type: "listTabs", sessionId: "ses_a" });
  assert.deepEqual(tabsA.map((tab) => tab.tabId), ["1"]);
  const tabsB = await message(listener, { type: "listTabs", sessionId: "ses_b" });
  assert.deepEqual(tabsB.map((tab) => tab.tabId), ["2"]);

  const rejected = await message(listener, {
    type: "snapshot",
    sessionId: "ses_a",
    tabId: 2,
  });
  assert.match(rejected.error, /does not belong/);

  const opened = await message(listener, {
    type: "open",
    sessionId: "ses_a",
    url: "http://localhost:5173/new",
  });
  assert.equal(opened.tabId, "3");
  const tabsAAfterOpen = await message(listener, { type: "listTabs", sessionId: "ses_a" });
  assert.deepEqual(tabsAAfterOpen.map((tab) => tab.tabId), ["1", "3"]);
  const tabsBAfterOpen = await message(listener, { type: "listTabs", sessionId: "ses_b" });
  assert.deepEqual(tabsBAfterOpen.map((tab) => tab.tabId), ["2"]);
});
