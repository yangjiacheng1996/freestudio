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
});

contextBridge.exposeInMainWorld("freestudio", api);
