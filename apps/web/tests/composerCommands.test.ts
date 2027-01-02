import { describe, expect, it } from "vitest";

import {
  filterSlashCommands,
  parseSlashCommand,
  sessionStatusLabel,
  slashCommandDraft,
  slashCommandQuery,
} from "../src/composerCommands";

describe("composer slash commands", () => {
  it("extracts queries only while typing the command name", () => {
    expect(slashCommandQuery("/")).toBe("");
    expect(slashCommandQuery("  /NE")).toBe("ne");
    expect(slashCommandQuery("/new ")).toBeNull();
    expect(slashCommandQuery("hello /new")).toBeNull();
  });

  it("filters matching slash commands", () => {
    expect(filterSlashCommands("ne").map((command) => command.name)).toEqual(["new"]);
    expect(filterSlashCommands("").map((command) => command.name)).toEqual([
      "new",
      "stop",
      "compact",
      "help",
      "model",
      "undo",
      "redo",
      "btw",
    ]);
    expect(filterSlashCommands("compact")[0]?.disabled).toBeUndefined();
    expect(filterSlashCommands("model")[0]?.disabled).toBeUndefined();
    expect(filterSlashCommands("zzz")).toEqual([]);
  });

  it("merges workspace commands such as Spec Kit commands into the slash menu", () => {
    const workspaceCommands = [
      {
        name: "speckit.specify",
        description: "Create or update the feature specification.",
        path: ".freestudio/commands/speckit.specify.md",
      },
      {
        name: "new",
        description: "Should not override the built-in command",
        path: ".freestudio/commands/new.md",
      },
    ];
    const all = filterSlashCommands("", workspaceCommands);
    expect(all.map((command) => command.name)).toEqual([
      "new",
      "stop",
      "compact",
      "help",
      "model",
      "undo",
      "redo",
      "btw",
      "speckit.specify",
    ]);
    const speckit = filterSlashCommands("speckit", workspaceCommands);
    expect(speckit).toEqual([
      {
        name: "speckit.specify",
        description: "Create or update the feature specification.",
        hint: "工作区",
        source: "workspace",
      },
    ]);
    expect(parseSlashCommand("/speckit.specify add offline smoke tests")).toEqual({
      name: "speckit.specify",
      args: "add offline smoke tests",
    });
  });

  it("builds a draft that completes into the composer without executing", () => {
    expect(slashCommandDraft("compact")).toBe("/compact ");
    expect(slashCommandQuery(slashCommandDraft("compact"))).toBeNull();
    expect(parseSlashCommand(slashCommandDraft("compact"))).toEqual({
      name: "compact",
      args: "",
    });
  });

  it("parses sent slash commands without treating normal prompts as commands", () => {
    expect(parseSlashCommand("/help")).toEqual({ name: "help", args: "" });
    expect(parseSlashCommand("  /NEW  ")).toEqual({ name: "new", args: "" });
    expect(parseSlashCommand("/model MiniMax-M4")).toEqual({
      name: "model",
      args: "MiniMax-M4",
    });
    expect(parseSlashCommand("请帮我 /new 一个项目")).toBeNull();
    expect(parseSlashCommand("/")).toEqual({ name: "", args: "" });
  });

  it("maps session statuses to user-facing labels", () => {
    expect(sessionStatusLabel("idle")).toBe("空闲");
    expect(sessionStatusLabel("running")).toBe("运行中");
    expect(sessionStatusLabel("waiting_input")).toBe("等待输入");
    expect(sessionStatusLabel("error")).toBe("错误");
    expect(sessionStatusLabel("custom")).toBe("custom");
  });
});
