import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

describe("storage settings entry", () => {
  it("exposes storage migration in the settings page", () => {
    const app = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
    const panel = readFileSync(new URL("../src/StorageSettings.tsx", import.meta.url), "utf8");
    const picker = readFileSync(new URL("../src/StorageDirectoryPicker.tsx", import.meta.url), "utf8");
    expect(app).toContain("存储与安全");
    expect(app).toContain("<StorageSettings client={client} onMigrated={handleStorageMigrated} />");
    expect(panel).toContain("存储目录更改");
    expect(panel).toContain("client.migrateStorage");
    expect(panel).toContain("StorageDirectoryPicker");
    expect(panel).toContain("restartRequired");
    expect(panel).toContain("autoRestart");
    expect(panel).toContain("正在迁移存储目录");
    expect(panel).toContain("runtime 已自动重启并恢复连接");
    expect(panel).toContain("await onMigrated(result)");
    expect(app).toContain("handleStorageMigrated");
    expect(panel).not.toContain("<select");
    expect(panel).not.toContain('type="text"');
    expect(picker).toContain("is_empty");
    expect(picker).toContain("已返回主目录");
    expect(picker).toContain("onClick={() => void load()}");
    expect(picker).not.toContain("directory-picker-path");
  });
});
