/// <reference types="vite/client" />

interface RuntimeConnectionInfo {
  baseUrl: string;
  instanceId: string;
  token: string;
}

interface FreestudioBridge {
  product: "freestudio";
  platform: string;
  getConnection(): Promise<RuntimeConnectionInfo>;
  openBrowser?(sessionId?: string): Promise<boolean>;
  selectDirectory?(): Promise<string | null>;
  openDirectory?(target: string): Promise<boolean>;
  writeClipboard?(text: string): Promise<boolean>;
}

interface Window {
  freestudio?: FreestudioBridge;
}
