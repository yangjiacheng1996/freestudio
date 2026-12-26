import { describe, expect, it } from "vitest";

import { API_PROTOCOL_VERSION } from "@freestudio/shared";

import viteConfig from "../vite.config";

describe("web scaffold", () => {
  it("shares the protocol version with the runtime contract", () => {
    expect(API_PROTOCOL_VERSION).toBe(1);
  });

  it("uses relative asset paths so Electron can load the UI over file://", () => {
    expect(viteConfig.base).toBe("./");
  });
});
