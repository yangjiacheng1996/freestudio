const DEFAULT_ORIGINS = [
  "http://127.0.0.1/*",
  "http://localhost/*",
  "https://html.duckduckgo.com/*",
];

const bridgeUrlInput = document.querySelector("#bridgeUrl");
const pairingCodeInput = document.querySelector("#pairingCode");
const originsInput = document.querySelector("#allowedOrigins");
const saveButton = document.querySelector("#save");
const status = document.querySelector("#status");

function showStatus(text, isError = false) {
  status.textContent = text;
  status.style.color = isError ? "#b91c1c" : "#166534";
}

async function loadOptions() {
  const stored = await chrome.storage.local.get(["bridgeUrl", "allowedOrigins", "connections"]);
  bridgeUrlInput.value = stored.bridgeUrl || "http://127.0.0.1:20001";
  originsInput.value = (stored.allowedOrigins || DEFAULT_ORIGINS).join(",");
  const count = Object.keys(stored.connections || {}).length;
  if (count > 0) {
    showStatus(`已保存 ${count} 个会话的浏览器连接。`);
  }
}

async function saveOptions() {
  const bridgeUrl = bridgeUrlInput.value.trim().replace(/\/$/, "");
  const pairingCode = pairingCodeInput.value.trim();
  const allowedOrigins = originsInput.value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
  if (!bridgeUrl) {
    showStatus("请填写 Bridge URL", true);
    return;
  }
  if (allowedOrigins.length === 0) {
    showStatus("至少保留一个允许的 origin", true);
    return;
  }
  saveButton.disabled = true;
  try {
    const granted = await chrome.permissions.request({ origins: allowedOrigins });
    if (!granted) {
      throw new Error("未授予所请求的网站访问权限");
    }
    const stored = await chrome.storage.local.get("connections");
    const connections = stored.connections && typeof stored.connections === "object"
      ? stored.connections
      : {};
    if (pairingCode) {
      const response = await fetch(`${bridgeUrl}/browser-bridge/pair`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: pairingCode }),
      });
      const payload = await response.json();
      if (!response.ok || !payload.ok || !payload.result?.token || !payload.result?.sessionId) {
        const message = typeof payload.error === "string"
          ? payload.error
          : `配对失败（HTTP ${response.status}）`;
        throw new Error(message);
      }
      const sessionId = payload.result.sessionId;
      const previous = connections[sessionId] || {};
      connections[sessionId] = {
        bridgeUrl,
        token: payload.result.token,
        clientId: previous.clientId || crypto.randomUUID(),
        browserInstanceId: payload.result.browserInstanceId || "",
        ownedTabIds: Array.isArray(previous.ownedTabIds) ? previous.ownedTabIds : [],
      };
    }
    if (Object.keys(connections).length === 0) {
      throw new Error("请先输入有效的一次性配对码");
    }
    await chrome.storage.local.set({ bridgeUrl, allowedOrigins, connections });
    await chrome.storage.local.remove([
      "token",
      "clientId",
      "sessionId",
      "browserInstanceId",
      "ownedTabIds",
    ]);
    pairingCodeInput.value = "";
    showStatus(`已保存 ${Object.keys(connections).length} 个会话的浏览器连接。`);
  } catch (error) {
    showStatus(error instanceof Error ? error.message : String(error), true);
  } finally {
    saveButton.disabled = false;
  }
}

saveButton.addEventListener("click", () => void saveOptions());
void loadOptions();
