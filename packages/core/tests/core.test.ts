import { describe, expect, it, vi } from "vitest";

import { RuntimeApiError, RuntimeClient, normalizeBaseUrl } from "../src/index";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

describe("core RuntimeClient", () => {
  it("normalizes base URLs", () => {
    expect(normalizeBaseUrl("http://127.0.0.1:20001///")).toBe("http://127.0.0.1:20001");
  });

  it("sends instance header and token and verifies health", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      const headers = init?.headers as Record<string, string>;
      expect(url).toBe("http://127.0.0.1:20001/api/v1/health");
      expect(headers.Authorization).toBe("Bearer token-1");
      expect(headers["X-Freestudio-Instance"]).toBe("instance-1");
      return jsonResponse(
        { status: "ok", version: "0.1.0", protocolVersion: 1, instanceId: "instance-1" },
        200,
        { "x-freestudio-instance": "instance-1" },
      );
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );
    const health = await client.health();
    expect(health.instanceId).toBe("instance-1");
  });

  it("invokes the ambient fetch with globalThis as its receiver", async () => {
    const originalFetch = globalThis.fetch;
    globalThis.fetch = function (this: unknown) {
      if (this !== globalThis) {
        throw new TypeError("Illegal invocation");
      }
      return Promise.resolve(
        jsonResponse(
          { status: "ok", version: "0.1.0", protocolVersion: 1, instanceId: "instance-1" },
          200,
          { "x-freestudio-instance": "instance-1" },
        ),
      );
    } as typeof fetch;
    try {
      const client = new RuntimeClient({
        baseUrl: "http://127.0.0.1:20001",
        instanceId: "instance-1",
        token: "token-1",
      });
      const health = await client.health();
      expect(health.instanceId).toBe("instance-1");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  it("rejects a response from another instance", async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse(
        { status: "ok", version: "0.1.0", protocolVersion: 1, instanceId: "instance-2" },
        200,
        { "x-freestudio-instance": "instance-2" },
      ),
    );
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );
    await expect(client.health()).rejects.toBeInstanceOf(RuntimeApiError);
  });

  it("fetches the session event cursor", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      expect(url).toBe("http://127.0.0.1:20001/api/v1/sessions/ses_1/event-cursor");
      return jsonResponse({ cursor: 42 }, 200, { "x-freestudio-instance": "instance-1" });
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );
    await expect(client.getSessionEventCursor("ses_1")).resolves.toEqual({ cursor: 42 });
  });

  it("fetches session events for the timeline", async () => {
    const event = {
      id: "evt_1",
      seq: 1,
      sessionId: "ses_1",
      runId: null,
      type: "schedule.completed",
      ts: "2026-12-31T20:00:00+08:00",
      payload: { status: "completed" },
      protocolVersion: 1,
    };
    const fetchMock = vi.fn(async (url: string) => {
      expect(url).toBe("http://127.0.0.1:20001/api/v1/sessions/ses_1/events");
      return jsonResponse([event], 200, { "x-freestudio-instance": "instance-1" });
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );
    await expect(client.listEvents("ses_1")).resolves.toEqual([event]);
  });

  it("fetches the current session browser pairing", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      expect(url).toBe(
        "http://127.0.0.1:20001/api/v1/sessions/ses_1/browser/pairing",
      );
      return jsonResponse(
        {
          sessionId: "ses_1",
          browserInstanceId: "browser_1",
          code: "AAAA-BBBB",
          bridgeUrl: "http://127.0.0.1:20001",
        },
        200,
        { "x-freestudio-instance": "instance-1" },
      );
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );
    await expect(client.getBrowserPairing("ses_1")).resolves.toMatchObject({
      sessionId: "ses_1",
      browserInstanceId: "browser_1",
    });
  });

  it("automatically ensures the current session browser host", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      expect(url).toBe(
        "http://127.0.0.1:20001/api/v1/sessions/ses_1/browser/ensure",
      );
      expect(init?.method).toBe("POST");
      return jsonResponse(
        { sessionId: "ses_1", browserInstanceId: "browser_1", status: "electron" },
        200,
        { "x-freestudio-instance": "instance-1" },
      );
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );
    await expect(client.ensureBrowser("ses_1")).resolves.toMatchObject({
      sessionId: "ses_1",
      status: "electron",
    });
  });

  it("reads and updates the session model", async () => {
    const calls: Array<{ url: string; init?: RequestInit | undefined }> = [];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (init?.method === "PATCH") {
        return jsonResponse(
          { id: "ses_1", agent_id: "agt_1", title: "T" },
          200,
          { "x-freestudio-instance": "instance-1" },
        );
      }
      return jsonResponse(
        {
          session_id: "ses_1",
          model_pk: "mdl_1",
          model_id: "m1",
          display_name: "M1",
          provider_id: "prv_1",
          provider_name: "Local",
          is_local: true,
          local_only: false,
          fallback_model_pks: [],
          options: [],
        },
        200,
        { "x-freestudio-instance": "instance-1" },
      );
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );
    const info = await client.getSessionModel("ses_1");
    expect(info.model_pk).toBe("mdl_1");
    expect(calls[0]?.url).toBe(
      "http://127.0.0.1:20001/api/v1/sessions/ses_1/model",
    );
    await client.setSessionModel("ses_1", "mdl_2");
    expect(calls[1]?.init?.method).toBe("PATCH");
    expect(JSON.parse(String(calls[1]?.init?.body))).toEqual({ model_pk: "mdl_2" });
  });

  it("passes delivery and remote confirmation flags when sending a prompt", async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      expect(JSON.parse(String(init?.body))).toEqual({
        content: "hello",
        delivery: "steer",
        confirm_remote: true,
      });
      return jsonResponse({ run_id: "", assistant_message_id: null, content: "", status: "queued" });
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );
    const result = await client.sendPrompt("ses_1", {
      content: "hello",
      delivery: "steer",
      confirm_remote: true,
    });
    expect(result.status).toBe("queued");
  });

  it("calls agent extension and template endpoints", async () => {
    const calls: Array<{ url: string; init?: RequestInit | undefined }> = [];
    const toolsPayload = {
      agent_id: "agt_1",
      tools_dir: "/tmp/tools",
      trusted_tools: [],
      valid: true,
      errors: [],
      files: [],
      tools: [],
    };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url.endsWith("/templates/code/fork")) {
        return jsonResponse(
          { id: "tpl_1", name: "Fork", version: "1.0.0", description: "d", config: {} },
          201,
          { "x-freestudio-instance": "instance-1" },
        );
      }
      if (url.includes("/skills")) {
        return jsonResponse(
          { agent_id: "agt_1", skills_dir: "/tmp/skills", enabled: ["a"], skills: [] },
          200,
          { "x-freestudio-instance": "instance-1" },
        );
      }
      if (url.includes("/mcp/status")) {
        return jsonResponse([], 200, { "x-freestudio-instance": "instance-1" });
      }
      if (url.includes("/mcp/demo/test")) {
        return jsonResponse(
          { ok: true, server: "demo", tools: ["demo_echo"], message: "ok", latency_ms: 1 },
          200,
          { "x-freestudio-instance": "instance-1" },
        );
      }
      if (url.includes("/mcp")) {
        return jsonResponse(
          { agent_id: "agt_1", config_path: "/tmp/mcp.json", content: "{}" },
          200,
          { "x-freestudio-instance": "instance-1" },
        );
      }
      if (url.includes("/tools")) {
        return jsonResponse(toolsPayload, 200, {
          "x-freestudio-instance": "instance-1",
        });
      }
      throw new Error(`unexpected url ${url}`);
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );
    await client.forkTemplate("code", { name: "Fork" });
    expect(calls[0]?.init?.method).toBe("POST");
    await client.updateAgentSkills("agt_1", ["a"]);
    expect(calls[1]?.init?.method).toBe("PUT");
    expect(JSON.parse(String(calls[1]?.init?.body))).toEqual({ enabled: ["a"] });
    const mcp = await client.getAgentMcp("agt_1");
    expect(mcp.config_path).toBe("/tmp/mcp.json");
    await client.updateAgentMcp("agt_1", '{"mcpServers":{}}');
    expect(calls[3]?.init?.method).toBe("PUT");
    expect(JSON.parse(String(calls[3]?.init?.body))).toEqual({
      content: '{"mcpServers":{}}',
    });
    await client.getAgentMcpStatuses("agt_1");
    expect(calls[4]?.url).toBe("http://127.0.0.1:20001/api/v1/agents/agt_1/mcp/status");
    await client.setAgentMcpServerEnabled("agt_1", "demo", false);
    expect(calls[5]?.init?.method).toBe("PATCH");
    expect(JSON.parse(String(calls[5]?.init?.body))).toEqual({ enabled: false });
    const tested = await client.testAgentMcp("agt_1", "demo");
    expect(tested.tools).toEqual(["demo_echo"]);
    expect(calls[6]?.url).toBe(
      "http://127.0.0.1:20001/api/v1/agents/agt_1/mcp/demo/test",
    );
    await client.getAgentTools("agt_1");
    await client.upsertAgentToolFile("agt_1", { path: "a.py", content: "@tool\ndef a(): pass" });
    expect(calls[8]?.init?.method).toBe("POST");
    await client.deleteAgentToolFile("agt_1", "a.py");
    expect(calls[9]?.init?.method).toBe("DELETE");
    await client.updateAgentToolTrust("agt_1", ["a"]);
    expect(calls[10]?.init?.method).toBe("PUT");
  });

  it("lists and expands workspace slash commands", async () => {
    const calls: Array<{ url: string; init?: RequestInit | undefined }> = [];
    const headers = { "x-freestudio-instance": "instance-1" };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url.endsWith("/commands/expand")) {
        return jsonResponse(
          {
            name: "speckit.specify",
            description: "Create spec",
            path: ".freestudio/commands/speckit.specify.md",
            prompt: "Create spec for hello",
          },
          200,
          headers,
        );
      }
      return jsonResponse(
        [
          {
            name: "speckit.specify",
            description: "Create spec",
            path: ".freestudio/commands/speckit.specify.md",
          },
        ],
        200,
        headers,
      );
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );
    await expect(client.listWorkspaceCommands("ses_1")).resolves.toHaveLength(1);
    expect(calls[0]?.url).toBe("http://127.0.0.1:20001/api/v1/sessions/ses_1/commands");
    const expanded = await client.expandWorkspaceCommand("ses_1", "speckit.specify", "hello");
    expect(expanded.prompt).toBe("Create spec for hello");
    expect(calls[1]?.url).toBe(
      "http://127.0.0.1:20001/api/v1/sessions/ses_1/commands/expand",
    );
    expect(JSON.parse(String(calls[1]?.init?.body))).toEqual({
      name: "speckit.specify",
      arguments: "hello",
    });
  });

  it("gets and migrates the storage directory", async () => {
    const calls: Array<{ url: string; init?: RequestInit | undefined }> = [];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url.endsWith("/storage/migrate")) {
        return jsonResponse(
          {
            storageDir: "/tmp/new-storage",
            previousStorageDir: "/tmp/old-storage",
            restartRequired: true,
            autoRestart: true,
            warning: null,
          },
          200,
          { "x-freestudio-instance": "instance-1" },
        );
      }
      return jsonResponse(
        {
          storageDir: "/tmp/old-storage",
          pointerFile: "/tmp/home/.freestudio.toml",
          schemaVersion: 7,
        },
        200,
        { "x-freestudio-instance": "instance-1" },
      );
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );
    await expect(client.getStorage()).resolves.toMatchObject({ schemaVersion: 7 });
    await client.migrateStorage({ path: "/tmp/new-storage", nonempty: "unique_subdirectory" });
    expect(calls[1]?.url).toBe("http://127.0.0.1:20001/api/v1/storage/migrate");
    expect(calls[1]?.init?.method).toBe("POST");
    expect(JSON.parse(String(calls[1]?.init?.body))).toEqual({
      path: "/tmp/new-storage",
      nonempty: "unique_subdirectory",
    });
  });

  it("uses cleanup config, confirmed run and audit endpoints", async () => {
    const calls: Array<{ url: string; init?: RequestInit | undefined }> = [];
    const headers = { "x-freestudio-instance": "instance-1" };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url.endsWith("/credentials/status")) {
        return jsonResponse(
          {
            mode: "local",
            warning: "local fallback",
            credentials: 1,
            legacyEncrypted: 0,
            plaintextHeaders: 0,
            plaintextFiles: 0,
            locations: [],
          },
          200,
          headers,
        );
      }
      if (url.endsWith("/storage/cleanup/run")) {
        return jsonResponse(
          { cacheDeleted: 1, tmpDeleted: 2, logsDeleted: 3, errors: 0 },
          200,
          headers,
        );
      }
      if (url.endsWith("/storage/cleanup/audit")) {
        return jsonResponse({ filesScanned: 1, findings: 0, locations: [] }, 200, headers);
      }
      return jsonResponse(
        {
          schemaVersion: 1,
          enabled: true,
          cacheMaxAgeDays: 7,
          tmpMaxAgeDays: 1,
          logMaxAgeDays: 30,
          logMaxBytes: 2097152,
          logBackupCount: 3,
          intervalHours: 6,
        },
        200,
        headers,
      );
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );

    await client.getCleanupConfig();
    await client.updateCleanupConfig({ enabled: false });
    await client.runCleanup(true);
    await client.auditCleanupLogs();
    await client.getCredentialStatus();

    expect(calls.map((call) => call.url)).toEqual([
      "http://127.0.0.1:20001/api/v1/storage/cleanup",
      "http://127.0.0.1:20001/api/v1/storage/cleanup",
      "http://127.0.0.1:20001/api/v1/storage/cleanup/run",
      "http://127.0.0.1:20001/api/v1/storage/cleanup/audit",
      "http://127.0.0.1:20001/api/v1/credentials/status",
    ]);
    expect(JSON.parse(String(calls[1]?.init?.body))).toEqual({ enabled: false });
    expect(JSON.parse(String(calls[2]?.init?.body))).toEqual({ confirmed: true });
  });

  it("uses schedule CRUD, preview and confirmed delete endpoints", async () => {
    const calls: Array<{ url: string; init?: RequestInit | undefined }> = [];
    const headers = { "x-freestudio-instance": "instance-1" };
    const schedule = {
      id: "sch_1",
      agent_id: "agt_1",
      session_id: "ses_1",
      cron: "*/5 * * * *",
      timezone: "UTC",
      prompt: "check",
      enabled: true,
      next_run_at: "2026-12-30T09:00:00+00:00",
      last_run_at: null,
      last_status: null,
      created_at: "2026-12-30T08:00:00+00:00",
      updated_at: "2026-12-30T08:00:00+00:00",
    };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url.endsWith("/schedules/preview")) {
        return jsonResponse({ next_run_at: schedule.next_run_at }, 200, headers);
      }
      if (url.endsWith("/schedules/sch_1") && init?.method === "DELETE") {
        return new Response(null, { status: 204, headers });
      }
      if (url.endsWith("/schedules/sch_1")) {
        return jsonResponse(schedule, 200, headers);
      }
      if (url.endsWith("/schedules") && init?.method === "POST") {
        return jsonResponse(schedule, 201, headers);
      }
      return jsonResponse([schedule], 200, headers);
    });
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "token-1" },
      fetchMock as unknown as typeof fetch,
    );

    await client.listSchedules("agt_1");
    await client.createSchedule({ agent_id: "agt_1", session_id: "ses_1", cron: "*/5 * * * *", prompt: "check" });
    await client.previewSchedule({ cron: "0 9 * * *", timezone: "UTC" });
    await client.updateSchedule("sch_1", { enabled: false });
    await client.resolveScheduleMissed("sch_1", "rerun_once");
    await client.deleteSchedule("sch_1", true);

    expect(calls.map((call) => call.url)).toEqual([
      "http://127.0.0.1:20001/api/v1/schedules?agent_id=agt_1",
      "http://127.0.0.1:20001/api/v1/schedules",
      "http://127.0.0.1:20001/api/v1/schedules/preview",
      "http://127.0.0.1:20001/api/v1/schedules/sch_1",
      "http://127.0.0.1:20001/api/v1/schedules/sch_1/missed",
      "http://127.0.0.1:20001/api/v1/schedules/sch_1",
    ]);
    expect(JSON.parse(String(calls[5]?.init?.body))).toEqual({ confirmed: true });
  });

  it("maps runtime error payloads", async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse(
        {
          error: {
            code: "auth.invalid_token",
            message: "认证令牌无效",
            hint: null,
            retryable: false,
          },
        },
        401,
      ),
    );
    const client = new RuntimeClient(
      { baseUrl: "http://127.0.0.1:20001", instanceId: "instance-1", token: "bad" },
      fetchMock as unknown as typeof fetch,
    );
    await expect(client.listProviders()).rejects.toMatchObject({
      code: "auth.invalid_token",
      status: 401,
    });
  });
});
