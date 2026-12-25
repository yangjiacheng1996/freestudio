interface FreestudioBridge {
  readonly product: "freestudio";
  readonly platform: NodeJS.Platform;
}

interface Window {
  readonly freestudio: FreestudioBridge;
}
