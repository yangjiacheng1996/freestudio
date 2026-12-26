interface RuntimeConnectionInfo {
  readonly baseUrl: string;
  readonly instanceId: string;
  readonly token: string;
}

interface FreestudioBridge {
  readonly product: "freestudio";
  readonly platform: NodeJS.Platform;
  getConnection(): Promise<RuntimeConnectionInfo>;
  openBrowser(): Promise<boolean>;
  selectDirectory?(): Promise<string | null>;
  writeClipboard?(text: string): Promise<boolean>;
}

interface Window {
  readonly freestudio: FreestudioBridge;
}
