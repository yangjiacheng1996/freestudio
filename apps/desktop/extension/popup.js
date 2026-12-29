const sessionsSelect = document.querySelector("#sessions");
const tabsSelect = document.querySelector("#tabs");
const snapshotButton = document.querySelector("#snapshot");
const screenshotButton = document.querySelector("#screenshot");
const openButton = document.querySelector("#open");
const urlInput = document.querySelector("#url");
const snapshotOutput = document.querySelector("#snapshot");
const screenshotOutput = document.querySelector("#screenshot");
const status = document.querySelector("#status");

function selectedSessionId() {
  return sessionsSelect.value;
}

function selectedTabId() {
  return Number(tabsSelect.value);
}

function showStatus(text) {
  status.textContent = text;
}

function clearOutput() {
  snapshotOutput.textContent = "";
  screenshotOutput.hidden = true;
}

async function loadTabs() {
  const sessionId = selectedSessionId();
  if (!sessionId) {
    showStatus("请先在 freestudio 当前会话中完成浏览器配对。");
    return;
  }
  const tabs = await chrome.runtime.sendMessage({ type: "listTabs", sessionId });
  if (!Array.isArray(tabs)) {
    showStatus(tabs?.error || "无法读取标签");
    return;
  }
  tabsSelect.replaceChildren();
  for (const tab of tabs) {
    const option = document.createElement("option");
    option.value = tab.tabId;
    option.textContent = `${tab.title || tab.url || tab.tabId}${tab.allowed ? "" : "（不允许）"}`;
    tabsSelect.append(option);
  }
  if (tabs.length === 0) {
    showStatus("此会话还没有标签，请让智能体打开页面或在 freestudio 中重新打开。");
  } else {
    showStatus("选择一个此会话的标签查看快照或截图。");
  }
}

async function loadConnections() {
  const connections = await chrome.runtime.sendMessage({ type: "listConnections" });
  if (!Array.isArray(connections)) {
    showStatus("无法读取会话连接");
    return;
  }
  sessionsSelect.replaceChildren();
  for (const connection of connections) {
    const option = document.createElement("option");
    option.value = connection.sessionId;
    option.textContent = connection.sessionId;
    sessionsSelect.append(option);
  }
  if (connections.length === 0) {
    showStatus("请先在 freestudio 当前会话中点击“浏览器”并完成配对。");
    return;
  }
  await loadTabs();
}

async function openPage() {
  const sessionId = selectedSessionId();
  const url = urlInput.value.trim();
  if (!sessionId || !url) {
    showStatus("请选择会话并输入要打开的 URL");
    return;
  }
  showStatus("正在打开页面...");
  const result = await chrome.runtime.sendMessage({ type: "open", sessionId, url });
  if (result?.error) {
    showStatus(result.error);
    return;
  }
  await loadTabs();
  showStatus("页面已打开，可在当前会话的标签列表中查看。");
}

async function refreshSnapshot() {
  const sessionId = selectedSessionId();
  if (!sessionId || !tabsSelect.value) return;
  showStatus("正在读取页面...");
  const result = await chrome.runtime.sendMessage({
    type: "snapshot",
    sessionId,
    tabId: selectedTabId(),
  });
  if (result?.error) {
    showStatus(result.error);
    return;
  }
  snapshotOutput.textContent = JSON.stringify(result, null, 2);
  showStatus(`已读取 ${result.title || result.url || "页面"}`);
}

async function refreshScreenshot() {
  const sessionId = selectedSessionId();
  if (!sessionId || !tabsSelect.value) return;
  showStatus("正在截图...");
  const result = await chrome.runtime.sendMessage({
    type: "screenshot",
    sessionId,
    tabId: selectedTabId(),
  });
  if (result?.error) {
    showStatus(result.error);
    return;
  }
  if (result?.png_base64) {
    screenshotOutput.src = `data:image/png;base64,${result.png_base64}`;
    screenshotOutput.hidden = false;
    showStatus("截图已更新");
  } else {
    showStatus("截图响应为空");
  }
}

openButton.addEventListener("click", () => void openPage());
urlInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") void openPage();
});
snapshotButton.addEventListener("click", () => void refreshSnapshot());
screenshotButton.addEventListener("click", () => void refreshScreenshot());
sessionsSelect.addEventListener("change", () => {
  clearOutput();
  void loadTabs();
});
tabsSelect.addEventListener("change", () => {
  clearOutput();
  void refreshSnapshot();
});

void loadConnections();
