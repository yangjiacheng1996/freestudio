import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

describe("credential settings entry", () => {
  it("shows storage mode, warnings and non-secret audit locations", () => {
    const app = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
    const panel = readFileSync(new URL("../src/CredentialSettings.tsx", import.meta.url), "utf8");
    expect(app).toContain("<CredentialSettings client={client} />");
    expect(panel).toContain("client.getCredentialStatus");
    expect(panel).toContain("status.warning");
    expect(panel).toContain("status.locations");
    expect(panel).not.toContain("api_key");
  });
});
