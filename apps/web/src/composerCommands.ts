export interface SlashCommandDefinition {
  name: string;
  description: string;
  disabled?: boolean;
  hint?: string;
  source?: "builtin" | "workspace";
}

export interface WorkspaceSlashCommand {
  name: string;
  description: string;
  path: string;
}

export const SLASH_COMMANDS: SlashCommandDefinition[] = [
  { name: "new", description: "新建一个空白会话" },
  { name: "stop", description: "停止当前运行中的任务" },
  { name: "compact", description: "手动压缩当前会话上下文" },
  { name: "help", description: "查看可用斜杠命令" },
  { name: "model", description: "切换当前会话模型（可带模型 ID 或名称）" },
  { name: "undo", description: "撤销上一个文件步骤快照" },
  { name: "redo", description: "重做被撤销的文件步骤快照" },
  { name: "btw", description: "侧问：临时提问，不写入会话历史（/btw 问题）" },
];

export const SESSION_STATUS_LABELS: Record<string, string> = {
  idle: "空闲",
  running: "运行中",
  waiting_input: "等待输入",
  error: "错误",
};

export function sessionStatusLabel(status: string): string {
  return SESSION_STATUS_LABELS[status] ?? status;
}

export function slashCommandQuery(prompt: string): string | null {
  const trimmed = prompt.trimStart();
  if (!trimmed.startsWith("/")) {
    return null;
  }
  const rest = trimmed.slice(1);
  if (/[\s]/.test(rest)) {
    return null;
  }
  return rest.toLowerCase();
}

export function slashCommandDraft(name: string): string {
  return `/${name} `;
}

export function filterSlashCommands(
  query: string | null,
  workspaceCommands: WorkspaceSlashCommand[] = [],
): SlashCommandDefinition[] {
  if (query === null) {
    return [];
  }
  const builtinNames = new Set(SLASH_COMMANDS.map((command) => command.name));
  const custom: SlashCommandDefinition[] = workspaceCommands
    .filter((command) => !builtinNames.has(command.name))
    .map((command) => ({
      name: command.name,
      description: command.description,
      hint: "工作区",
      source: "workspace",
    }));
  return [...SLASH_COMMANDS, ...custom].filter((command) => command.name.startsWith(query));
}

export function parseSlashCommand(input: string): { name: string; args: string } | null {
  const trimmed = input.trim();
  if (!trimmed.startsWith("/")) {
    return null;
  }
  const match = /^\/(\S*)(?:\s+([\s\S]*))?$/.exec(trimmed);
  if (!match) {
    return null;
  }
  return {
    name: (match[1] ?? "").toLowerCase(),
    args: (match[2] ?? "").trim(),
  };
}
