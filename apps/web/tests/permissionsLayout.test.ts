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

  it("requires explicit risk confirmation before saving free mode", () => {
    const source = readFileSync(new URL("../src/ToolPermissionsPage.tsx", import.meta.url), "utf8");
    expect(source).toContain('value: "free"');
    expect(source).toContain('preset === "free" && !freeConfirmed');
    expect(source).toContain("我已了解风险，确认对该 Agent 关闭全部工具审批");
    expect(source).toContain("permission-free-warning");
    expect(source).toContain("工具实现自身的文件与工作区限制");
  });
});
