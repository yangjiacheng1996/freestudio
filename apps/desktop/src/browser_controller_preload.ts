import { contextBridge, ipcRenderer } from "electron";

interface NavigateResult {
  ok: boolean;
  url?: string;
  error?: string;
}

contextBridge.exposeInMainWorld(
  "freestudioBrowser",
  Object.freeze({
    navigate: (url: string): Promise<NavigateResult> =>
      ipcRenderer.invoke("freestudio:browser-navigate", url) as Promise<NavigateResult>,
  }),
);
