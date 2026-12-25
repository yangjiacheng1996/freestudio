import { describe, expect, it } from "vitest";

import { runtimeProtocolVersion } from "../src/index";

describe("core package", () => {
  it("reports the shared protocol version", () => {
    expect(runtimeProtocolVersion()).toBe(1);
  });
});
