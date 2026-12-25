import { API_PROTOCOL_VERSION } from "@freestudio/shared";

export interface RuntimeClientConfig {
  baseUrl: string;
}

export function runtimeProtocolVersion(): number {
  return API_PROTOCOL_VERSION;
}
