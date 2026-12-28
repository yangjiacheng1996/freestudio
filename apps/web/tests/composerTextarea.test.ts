import { describe, expect, it } from "vitest";

import { COMPOSER_MAX_LINES, composerMaxHeight } from "../src/composerTextarea";

describe("composer textarea autosize", () => {
  it("caps the composer at 8 lines including padding and border", () => {
    expect(COMPOSER_MAX_LINES).toBe(8);
    expect(composerMaxHeight(24, 14.4, 2)).toBeCloseTo(208.4, 5);
  });
});
