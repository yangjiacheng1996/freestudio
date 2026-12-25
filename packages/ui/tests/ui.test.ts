import { describe, expect, it } from "vitest";

import { StudioShell } from "../src/index";

describe("ui package", () => {
  it("exports the shell component", () => {
    expect(typeof StudioShell).toBe("function");
  });
});
