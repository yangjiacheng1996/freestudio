import type { ToolCallApiModel } from "@freestudio/core";
import { describe, expect, it } from "vitest";

import { groupCompactTimelineItems, summarizeToolCalls } from "../src/timelineGroups";

function call(id: string, name: string, status = "completed"): ToolCallApiModel {
  return {
    id,
    run_id: "run_1",
    tool_name: name,
    args: {},
    status,
    result: null,
    started_at: "2027-01-03T00:00:00Z",
    finished_at: "2027-01-03T00:00:01Z",
  };
}

describe("compact timeline tool groups", () => {
  it("summarizes many commands, browser use and skills into one line", () => {
    const calls = [
      ...Array.from({ length: 80 }, (_, index) => call(`cmd-${index}`, "run_command")),
      call("browser-1", "browser_open"),
      call("skill-1", "load_skill"),
    ];
    expect(summarizeToolCalls(calls)).toEqual([
      "已运行 80 条命令",
      "已使用 browser",
      "已探索 1 个技能",
    ]);
  });

  it("summarizes edit, read, plan, subagent and other tools", () => {
    const calls = [
      call("edit-1", "write_file"),
      call("read-1", "read_file"),
      call("read-2", "grep_search"),
      call("plan-1", "write_todos"),
      call("sub-1", "subagent"),
      call("other-1", "format_json"),
    ];
    expect(summarizeToolCalls(calls)).toEqual([
      "已编辑 1 个文件",
      "已读取 2 项",
      "已委派 1 个子智能体",
      "已更新计划 1 次",
      "已调用 1 个工具",
    ]);
  });

  it("groups only consecutive tool calls and keeps message boundaries", () => {
    const messages = [
      { kind: "message", id: "user-1" },
      { kind: "tool", call: call("t1", "run_command") },
      { kind: "tool", call: call("t2", "read_file") },
      { kind: "message", id: "assistant-1" },
      { kind: "tool", call: call("t3", "write_file") },
    ];
    const grouped = groupCompactTimelineItems(messages);
    expect(grouped).toHaveLength(4);
    expect(grouped[1]).toMatchObject({
      kind: "tool-group",
      key: "tool-group-t1",
    });
    expect("calls" in grouped[1]! && grouped[1].calls.map((item) => item.id)).toEqual(["t1", "t2"]);
    expect(grouped[2]).toEqual({ kind: "message", id: "assistant-1" });
    expect(grouped[3]).toMatchObject({ kind: "tool-group", key: "tool-group-t3" });
  });
});
