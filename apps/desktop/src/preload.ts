import { contextBridge, ipcRenderer } from "electron";

interface RuntimeConnection {
  baseUrl: string;
  instanceId: string;
  token: string;
}

const api = Object.freeze({
  product: "freestudio",
  platform: process.platform,
  getConnection: (): Promise<RuntimeConnection> =>
    ipcRenderer.invoke("freestudio:get-connection") as Promise<RuntimeConnection>,
  openBrowser: (sessionId?: string): Promise<boolean> =>
    ipcRenderer.invoke("freestudio:open-browser", sessionId) as Promise<boolean>,
  selectDirectory: (): Promise<string | null> =>
    ipcRenderer.invoke("freestudio:select-directory") as Promise<string | null>,
  openDirectory: (target: string): Promise<boolean> =>
    ipcRenderer.invoke("freestudio:open-directory", target) as Promise<boolean>,
  writeClipboard: (text: string): Promise<boolean> =>
    ipcRenderer.invoke("freestudio:write-clipboard", text) as Promise<boolean>,
});

contextBridge.exposeInMainWorld("freestudio", api);
