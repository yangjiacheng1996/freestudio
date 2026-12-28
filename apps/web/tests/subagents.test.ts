import type { SubagentSessionApiModel, ToolCallApiModel } from "@freestudio/core";
import { describe, expect, it } from "vitest";

import {
  matchSubagentChild,
  parseSubagentResult,
  subagentAgentType,
  subagentDescription,
  subagentStatusInfo,
} from "../src/subagents";

const child: SubagentSessionApiModel = {
  id: "ses_child",
  agent_id: "agt_1",
  workspace_id: "wsp_1",
  title: "探索代码",
  status: "idle",
  parent_session_id: "ses_parent",
  subagent_type: "explore",
  parent_tool_call_id: "call_1",
  model_pk: null,
  summary: "找到文件",
  last_run_status: "completed",
  last_run_error: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const call: ToolCallApiModel = {
  id: "call_1",
  run_id: "run_1",
  tool_name: "subagent",
  args: { agent: "explore", description: "探索代码", prompt: "查找文件" },
  permission_action: "subagent",
  permission_resources: ["explore"],
  permission_effect: "allow",
  permission_source: "preset",
  permission_reason: "preset allows subagent delegation",
  status: "completed",
  result: {
    content: JSON.stringify({
      sessionID: "ses_child",
      status: "running",
      output: "background",
    }),
    status: "success",
  },
  started_at: null,
  finished_at: null,
};

describe("subagent frontend helpers", () => {
  it("matches a child session by parent_tool_call_id, args or result sessionID", () => {
    expect(matchSubagentChild(call, [child])?.id).toBe("ses_child");
    expect(matchSubagentChild({ ...call, id: "other", result: null }, [child])).toBeNull();
    expect(
      matchSubagentChild(
        { ...call, id: "other", args: { agent: "explore", sessionID: "ses_child" } },
        [child],
      )?.id,
    ).toBe("ses_child");
    expect(matchSubagentChild({ ...call, id: "other" }, [])).toBeNull();
  });

  it("parses tool result JSON and reads labels", () => {
    expect(parseSubagentResult(call.result)?.sessionID).toBe("ses_child");
    expect(parseSubagentResult("not-json")).toBeNull();
    expect(subagentDescription(call, child)).toBe("探索代码");
    expect(subagentAgentType(call, child)).toBe("explore");
  });

  it("maps child status and last run outcome", () => {
    expect(subagentStatusInfo({ ...child, status: "running" })).toEqual({
      label: "运行中",
      tone: "running",
    });
    expect(subagentStatusInfo({ ...child, status: "waiting_input" })).toEqual({
      label: "等待审批/回答",
      tone: "waiting",
    });
    expect(subagentStatusInfo({ ...child, status: "idle", last_run_status: "failed" })).toEqual({
      label: "失败",
      tone: "failed",
    });
    expect(subagentStatusInfo({ ...child, last_run_status: "cancelled" })).toEqual({
      label: "已取消",
      tone: "cancelled",
    });
    expect(subagentStatusInfo(child)).toEqual({ label: "已完成", tone: "completed" });
  });
});
