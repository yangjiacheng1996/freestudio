import { describe, expect, it } from "vitest";

import { API_PROTOCOL_VERSION } from "../src/index";

describe("shared API contract", () => {
  it("starts at protocol version 1", () => {
    expect(API_PROTOCOL_VERSION).toBe(1);
  });
});
