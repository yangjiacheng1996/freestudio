import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

describe("Web and storage navigation entries", () => {
  it("keeps both browser and storage settings buttons", () => {
    const source = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
    expect(source).toContain("浏览器");
    expect(source).toContain("存储与安全");
    expect(source).toContain("onClick={() => void ensureBrowser()}");
    expect(source).toContain("onClick={() => setActiveView(\"storage\")}");
    expect(source).toContain("存储目录更改");
    expect(source).toContain("清理与日志安全");
    expect(source).toContain("凭据安全");
    expect(source).toContain("同步与远端备份");
    expect(source).toContain("storage-submenu");
    expect(source).toContain("primary-nav-divider");
    expect(source).not.toContain("storage-submenu-title");
    expect(source).toContain("sidebar-collapse-toggle");
    expect(source).toContain("sidebarCollapsed");
    expect(source).toContain("SIDEBAR_COLLAPSED_WIDTH");
  });
});
