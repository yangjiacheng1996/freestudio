import type { ToolCallApiModel } from "@freestudio/core";

export interface TimelineToolLike {
  kind: string;
  call?: ToolCallApiModel;
}

export type CompactTimelineEntry<T> =
  | T
  | { kind: "tool-group"; key: string; calls: ToolCallApiModel[] };

/** Group consecutive tool calls for the compact timeline preset. */
export function groupCompactTimelineItems<T extends TimelineToolLike>(
  items: T[],
): Array<CompactTimelineEntry<T>> {
  const result: Array<CompactTimelineEntry<T>> = [];
  for (const item of items) {
    if (item.kind === "tool" && item.call) {
      const last = result[result.length - 1];
      if (last && last.kind === "tool-group" && "calls" in last) {
        last.calls.push(item.call);
        continue;
      }
      result.push({
        kind: "tool-group",
        key: `tool-group-${item.call.id}`,
        calls: [item.call],
      });
      continue;
    }
    result.push(item);
  }
  return result;
}

/** Build the one-line summary used by compact tool activity groups. */
export function summarizeToolCalls(calls: ToolCallApiModel[]): string[] {
  let shell = 0;
  let browser = 0;
  let webFetch = 0;
  let webSearch = 0;
  let read = 0;
  let edit = 0;
  let plan = 0;
  let skill = 0;
  let subagent = 0;
  let other = 0;
  for (const call of calls) {
    const name = call.tool_name;
    if (
      name === "run_command" ||
      name === "run_background_command" ||
      name === "wait_background_command"
    ) {
      shell += 1;
    } else if (name.startsWith("browser_")) {
      browser += 1;
    } else if (name === "web_fetch") {
      webFetch += 1;
    } else if (name === "web_search") {
      webSearch += 1;
    } else if (
      name === "ls" ||
      name === "read_file" ||
      name === "glob_search" ||
      name === "grep_search"
    ) {
      read += 1;
    } else if (
      name === "write_file" ||
      name === "edit_file" ||
      name === "delete_file" ||
      name === "move_file" ||
      name === "apply_patch"
    ) {
      edit += 1;
    } else if (name === "write_todos") {
      plan += 1;
    } else if (name === "load_skill") {
      skill += 1;
    } else if (name === "task" || name.startsWith("subagent")) {
      subagent += 1;
    } else {
      other += 1;
    }
  }
  const parts: string[] = [];
  if (shell > 0) {
    parts.push(`已运行 ${shell} 条命令`);
  }
  if (browser > 0) {
    parts.push("已使用 browser");
  }
  if (webFetch > 0) {
    parts.push(`已抓取 ${webFetch} 个网页`);
  }
  if (webSearch > 0) {
    parts.push(`已搜索 ${webSearch} 次`);
  }
  if (edit > 0) {
    parts.push(`已编辑 ${edit} 个文件`);
  }
  if (read > 0) {
    parts.push(`已读取 ${read} 项`);
  }
  if (skill > 0) {
    parts.push(`已探索 ${skill} 个技能`);
  }
  if (subagent > 0) {
    parts.push(`已委派 ${subagent} 个子智能体`);
  }
  if (plan > 0) {
    parts.push(`已更新计划 ${plan} 次`);
  }
  if (other > 0) {
    parts.push(`已调用 ${other} 个工具`);
  }
  return parts.length > 0 ? parts : ["已调用工具"];
}
