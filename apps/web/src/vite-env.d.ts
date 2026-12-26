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
  openBrowser?(): Promise<boolean>;
  selectDirectory?(): Promise<string | null>;
}

interface Window {
  freestudio?: FreestudioBridge;
}
