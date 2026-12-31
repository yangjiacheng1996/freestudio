import { describe, expect, it, vi } from "vitest";

import { RuntimeClient } from "../src/index";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "x-freestudio-instance": "instance-1" },
  });
}

describe("sync client", () => {
  it("uses the sync configuration, test and backup contracts", async () => {
    const calls: Array<{ url: string; init?: RequestInit | undefined }> = [];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      return jsonResponse({ ok: true });
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );

    await client.getSyncConfig();
    await client.updateSyncConfig({ enabled: true });
    await client.testSyncConnection();
    await client.clearSyncErrors();
    await client.runSyncBackup("storage");
    await client.listSyncBackups();
    await client.deleteSyncBackup("backup-1", true);
    await client.restoreSyncBackup("backup-1", true);

    expect(calls.map((call) => call.url)).toEqual([
      "http://127.0.0.1:20001/api/v1/sync",
      "http://127.0.0.1:20001/api/v1/sync",
      "http://127.0.0.1:20001/api/v1/sync/test",
      "http://127.0.0.1:20001/api/v1/sync/clear-errors",
      "http://127.0.0.1:20001/api/v1/sync/run",
      "http://127.0.0.1:20001/api/v1/sync/backups",
      "http://127.0.0.1:20001/api/v1/sync/backups/backup-1",
      "http://127.0.0.1:20001/api/v1/sync/restore",
    ]);
    expect(JSON.parse(String(calls[1]?.init?.body))).toEqual({ enabled: true });
    expect(JSON.parse(String(calls[4]?.init?.body))).toEqual({ module: "storage", confirmed: true });
    expect(JSON.parse(String(calls[6]?.init?.body))).toEqual({ confirmed: true });
    expect(JSON.parse(String(calls[7]?.init?.body))).toEqual({ name: "backup-1", confirmed: true });
  });
});
