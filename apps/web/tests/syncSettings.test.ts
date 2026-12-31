import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

describe("sync settings", () => {
  it("exposes encrypted remote backup configuration and actions", () => {
    const app = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
    const panel = readFileSync(new URL("../src/SyncSettings.tsx", import.meta.url), "utf8");
    const css = readFileSync(new URL("../src/styles.css", import.meta.url), "utf8");
    expect(app).toContain("<SyncSettings");
    expect(panel).toContain("client.getSyncConfig");
    expect(panel).toContain('role="switch"');
    expect(panel).toContain("aria-checked");
    expect(panel).toContain("client.updateSyncConfig");
    expect(panel).toContain("client.testSyncConnection");
    expect(panel).toContain("TestResultModal");
    expect(panel).toContain("setTestResult");
    expect(panel).toContain("client.runSyncBackup");
    expect(panel).toContain("client.clearSyncErrors");
    expect(panel).toContain("清除历史错误记录");
    expect(panel).toContain("上次记录");
    expect(panel).toContain("config/sync.json");
    expect(panel).toContain("logs/cache/tmp");
    expect(panel).toContain("立即备份存储");
    expect(panel).not.toContain("立即备份配置");
    expect(panel).toContain("!config.enabled || ioBusy");
    expect(panel).toContain("请先勾选“启用远端备份”并保存配置");
    expect(panel).toContain("存储自动备份已关闭，但可以手动立即备份");
    expect(panel).toContain("client.listSyncBackups");
    expect(panel).toContain("client.restoreSyncBackup");
    expect(panel).toContain("client.deleteSyncBackup");
    expect(panel).toContain("永久删除远端备份");
    expect(panel).toContain("deleting");
    expect(panel).toContain("ioBusy");
    expect(panel).toContain("toggleEnabled");
    expect(panel).toContain("switching");
    expect(panel).toContain("<progress");
    expect(panel).toContain("恢复备份");
    expect(panel).toContain("restore-backup-actions");
    expect(panel).toContain('<div className="restore-backup-row"');
    expect(css).toContain(".restore-backup-actions");
    expect(css).toContain("margin-left: auto");
    expect(panel).toContain("formatBackupTime");
    expect(panel).toContain("toLocaleString");
    expect(panel).toContain("backup-日期-时间-16位UUID");
  });
});
