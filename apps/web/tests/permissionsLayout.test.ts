import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

describe("agent tool permission layout", () => {
  it("keeps built-in hard guardrails above the expandable exception rules", () => {
    const source = readFileSync(new URL("../src/ToolPermissionsPage.tsx", import.meta.url), "utf8");
    const guardrailIndex = source.indexOf("<h3>内置硬红线");
    const exceptionIndex = source.indexOf("<h3>例外规则");
    expect(guardrailIndex).toBeGreaterThanOrEqual(0);
    expect(exceptionIndex).toBeGreaterThanOrEqual(0);
    expect(guardrailIndex).toBeLessThan(exceptionIndex);
  });

  it("uses standard as the initial permission preset", () => {
    const source = readFileSync(new URL("../src/ToolPermissionsPage.tsx", import.meta.url), "utf8");
    expect(source).toContain('useState<PermissionPreset>("standard")');
  });
});
