export const API_PROTOCOL_VERSION = 1 as const;

export interface RuntimeHealth {
  status: "ok";
  version: string;
  protocolVersion: number;
  instanceId: string;
}
