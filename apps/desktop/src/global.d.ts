interface RuntimeConnectionInfo {
  readonly baseUrl: string;
  readonly instanceId: string;
  readonly token: string;
}

interface FreestudioBridge {
  readonly product: "freestudio";
  readonly platform: NodeJS.Platform;
  getConnection(): Promise<RuntimeConnectionInfo>;
}

interface Window {
  readonly freestudio: FreestudioBridge;
}
