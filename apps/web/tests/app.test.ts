import { describe, expect, it } from "vitest";

import { API_PROTOCOL_VERSION } from "@freestudio/shared";

describe("web scaffold", () => {
  it("shares the protocol version with the runtime contract", () => {
    expect(API_PROTOCOL_VERSION).toBe(1);
  });
});
