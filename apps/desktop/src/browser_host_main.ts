import fs from "node:fs";

import { app, Menu } from "electron";

import { BrowserHost, createBrowserHostServer } from "./browser_host";

const token = process.env.FREESTUDIO_BROWSER_HOST_TOKEN || "";
const readyPath = process.env.FREESTUDIO_BROWSER_HOST_READY || "";
if (!token) {
  throw new Error("FREESTUDIO_BROWSER_HOST_TOKEN is required");
}

Menu.setApplicationMenu(null);

const host = new BrowserHost();
host.registerControllerIpc();
const server = createBrowserHostServer(host, token);

void app.whenReady().then(async () => {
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
}).catch((error) => {
  console.error("Failed to start Electron browser host", error);
  app.quit();
});

app.on("before-quit", () => {
  host.close();
  server.close();
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});

process.on("SIGTERM", () => app.quit());
