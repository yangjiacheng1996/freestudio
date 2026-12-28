import { describe, expect, it } from "vitest";

import { SLASH_COMMANDS, filterSlashCommands } from "../src/composerCommands";
import {
  TIMELINE_PRESETS,
  timelineCategoryForTool,
  timelineMessageVisible,
  timelinePreset,
  type TimelineCategory,
} from "../src/timelinePresets";
import { parseToolResult } from "../src/toolResultContract";

describe("timeline display presets", () => {
  it("defines the five presets in constitution order", () => {
    expect(TIMELINE_PRESETS.map((preset) => preset.id)).toEqual([
      "text-only",
      "quiet",
      "compact",
      "detailed",
      "everything",
    ]);
  });

  it("hides all activity categories in text-only mode", () => {
    const categories = Object.values(timelinePreset("text-only").categories);
    expect(categories.every((category) => !category.visible)).toBe(true);
  });

  it("shows all activity and expands defaults in everything mode", () => {
    const categories = Object.values(timelinePreset("everything").categories);
    expect(categories.every((category) => category.visible && category.defaultOpen)).toBe(true);
  });

  it("keeps thinking hidden in compact mode but visible in detailed mode", () => {
    expect(timelinePreset("compact").categories.thinking.visible).toBe(false);
    expect(timelinePreset("detailed").categories.thinking.visible).toBe(true);
    expect(timelinePreset("detailed").categories.thinking.defaultOpen).toBe(false);
  });

  it("hides subagent report cards and notices in text-only mode", () => {
    expect(timelineMessageVisible("user", "text-only")).toBe(true);
    expect(timelineMessageVisible("assistant", "text-only")).toBe(true);
    expect(timelineMessageVisible("notice", "text-only")).toBe(false);
    expect(timelineMessageVisible("subagent_result", "text-only")).toBe(false);
    expect(timelineMessageVisible("subagent_result", "quiet")).toBe(true);
  });

  it("maps tool names to activity categories", () => {
    expect(timelineCategoryForTool("run_command")).toBe("shell");
    expect(timelineCategoryForTool("edit_file")).toBe("edit");
    expect(timelineCategoryForTool("subagent")).toBe("subagents");
    expect(timelineCategoryForTool("read_file")).toBe("tools");
    const categories: TimelineCategory[] = ["shell", "edit", "thinking", "subagents", "notices", "tools"];
    for (const category of categories) {
      expect(timelinePreset("detailed").categories[category]).toBeDefined();
    }
  });
});

describe("tool result render contract", () => {
  it("parses a known v1 render contract", () => {
    const parsed = parseToolResult({
      content: "wrote file",
      status: "success",
      render: {
        type: "file",
        version: 1,
        payload: { path: "/a.txt", content: "wrote file" },
      },
    });
    expect(parsed.render?.type).toBe("file");
    expect(parsed.render?.version).toBe(1);
    expect(parsed.render?.payload.path).toBe("/a.txt");
    expect(parsed.fallbackJson).toBeNull();
  });

  it("falls back to generic JSON for unknown types or future versions", () => {
    const unknownType = parseToolResult({
      content: "x",
      render: { type: "future-widget", version: 1, payload: { a: 1 } },
    });
    expect(unknownType.render).toBeNull();
    expect(unknownType.fallbackJson).toContain("future-widget");
    const futureVersion = parseToolResult({
      content: "x",
      render: { type: "terminal", version: 2, payload: { output: "hi" } },
    });
    expect(futureVersion.render).toBeNull();
    expect(futureVersion.fallbackJson).toContain('"version": 2');
  });

  it("keeps legacy plain string and object results readable", () => {
    expect(parseToolResult("legacy text").content).toBe("legacy text");
    const legacyObject = parseToolResult({ content: "old object result", status: "success" });
    expect(legacyObject.content).toBe("old object result");
    expect(legacyObject.render).toBeNull();
    expect(legacyObject.fallbackJson).toContain("old object result");
  });
});

describe("slash commands in section C", () => {
  it("enables /model and keeps it discoverable", () => {
    const modelCommand = SLASH_COMMANDS.find((command) => command.name === "model");
    expect(modelCommand?.disabled).not.toBe(true);
    expect(filterSlashCommands("mo").map((command) => command.name)).toContain("model");
  });
});
