export type TimelinePreset = "text-only" | "quiet" | "compact" | "detailed" | "everything";

export type TimelineCategory =
  | "shell"
  | "edit"
  | "thinking"
  | "subagents"
  | "notices"
  | "tools";

export interface TimelineCategorySetting {
  visible: boolean;
  defaultOpen: boolean;
}

export interface TimelinePresetConfig {
  id: TimelinePreset;
  label: string;
  description: string;
  categories: Record<TimelineCategory, TimelineCategorySetting>;
}

export const TIMELINE_PRESET_STORAGE_KEY = "freestudio.timelinePreset";

const ALL_CATEGORIES: TimelineCategory[] = [
  "shell",
  "edit",
  "thinking",
  "subagents",
  "notices",
  "tools",
];

function settings(
  overrides: Partial<Record<TimelineCategory, Partial<TimelineCategorySetting>>> = {},
  base: TimelineCategorySetting = { visible: true, defaultOpen: false },
): Record<TimelineCategory, TimelineCategorySetting> {
  const result = {} as Record<TimelineCategory, TimelineCategorySetting>;
  for (const category of ALL_CATEGORIES) {
    result[category] = { ...base, ...overrides[category] };
  }
  return result;
}

export const TIMELINE_PRESETS: TimelinePresetConfig[] = [
  {
    id: "text-only",
    label: "仅文本",
    description: "只显示用户与助手的正式文本。",
    categories: settings({}, { visible: false, defaultOpen: false }),
  },
  {
    id: "quiet",
    label: "安静",
    description: "只显示通知与子智能体进展，隐藏工具与思考细节。",
    categories: settings(
      {
        notices: { visible: true },
        subagents: { visible: true },
        shell: { visible: false },
        edit: { visible: false },
        thinking: { visible: false },
        tools: { visible: false },
      },
      { visible: false, defaultOpen: false },
    ),
  },
  {
    id: "compact",
    label: "紧凑",
    description: "显示全部活动类别，但默认折叠细节与思考过程。",
    categories: settings(
      { thinking: { visible: false } },
      { visible: true, defaultOpen: false },
    ),
  },
  {
    id: "detailed",
    label: "详情",
    description: "显示全部活动类别与思考过程，详细内容默认折叠。",
    categories: settings({}, { visible: true, defaultOpen: false }),
  },
  {
    id: "everything",
    label: "一切",
    description: "显示全部活动类别并默认展开所有细节与思考过程。",
    categories: settings({}, { visible: true, defaultOpen: true }),
  },
];

export function timelinePreset(id: TimelinePreset): TimelinePresetConfig {
  return TIMELINE_PRESETS.find((preset) => preset.id === id) ?? TIMELINE_PRESETS[3]!;
}

export function loadTimelinePreset(): TimelinePreset {
  try {
    const stored = window.localStorage.getItem(TIMELINE_PRESET_STORAGE_KEY);
    if (TIMELINE_PRESETS.some((preset) => preset.id === stored)) {
      return stored as TimelinePreset;
    }
  } catch {
    // Ignore storage access failures.
  }
  return "detailed";
}

export function saveTimelinePreset(preset: TimelinePreset): void {
  try {
    window.localStorage.setItem(TIMELINE_PRESET_STORAGE_KEY, preset);
  } catch {
    // Ignore storage access failures.
  }
}


export function timelineMessageVisible(
  role: string,
  preset: TimelinePreset,
): boolean {
  if (role === "notice") {
    return timelinePreset(preset).categories.notices.visible;
  }
  if (role === "subagent_result") {
    return timelinePreset(preset).categories.subagents.visible;
  }
  return true;
}

export function timelineCategoryForTool(toolName: string): TimelineCategory {
  if (
    toolName === "run_command" ||
    toolName === "run_background_command" ||
    toolName === "wait_background_command"
  ) {
    return "shell";
  }
  if (["write_file", "edit_file", "delete_file", "move_file", "apply_patch"].includes(toolName)) {
    return "edit";
  }
  if (toolName === "task" || toolName.startsWith("subagent")) {
    return "subagents";
  }
  return "tools";
}
