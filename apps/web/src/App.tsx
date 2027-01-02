import {
  RuntimeClient,
  type ContextUsageApiModel,
  type MessageApiModel,
  type StorageMigrateApiModel,
  type SubagentSessionApiModel,
  type ToolCallApiModel,
} from "@freestudio/core";
import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent as ReactChangeEvent,
  type ClipboardEvent as ReactClipboardEvent,
  type FormEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactElement,
  type ReactNode,
} from "react";

import { AlertModal } from "./AlertModal";
import {
  filterSlashCommands,
  parseSlashCommand,
  sessionStatusLabel,
  slashCommandDraft,
  slashCommandQuery,
  SLASH_COMMANDS,
} from "./composerCommands";
import { resizeComposerTextarea } from "./composerTextarea";
import { AgentIOSection } from "./AgentIOSection";
import { CreateAgentModal } from "./CreateAgentModal";
import { CleanupSettings } from "./CleanupSettings";
import { CommandPalette, type CommandPaletteItem } from "./CommandPalette";
import { CredentialSettings } from "./CredentialSettings";
import { DeleteAgentModal } from "./DeleteAgentModal";
import { EditAgentModal, type AgentEditTab } from "./EditAgentModal";
import type { ExtensionSection } from "./ExtensionsPage";
import { InitializationScreen } from "./InitializationScreen";
import { InteractionForm } from "./InteractionForm";
import { Markdown } from "./Markdown";
import { Modal } from "./Modal";
import { ProviderLogo } from "./ProviderLogo";
import { RenameSessionModal } from "./RenameSessionModal";
import { SettingsPage } from "./SettingsPage";
import { SchedulesPanel } from "./SchedulesPanel";
import { StorageSettings } from "./StorageSettings";
import { SyncSettings } from "./SyncSettings";
import {
  matchSubagentChild,
  subagentAgentType,
  subagentDescription,
  subagentPrompt,
  subagentStatusInfo,
  type SubagentStatusInfo,
} from "./subagents";
import {
  loadTimelinePreset,
  saveTimelinePreset,
  timelineCategoryForTool,
  timelineMessageVisible,
  timelinePreset,
  TIMELINE_PRESETS,
  type TimelinePreset,
} from "./timelinePresets";
import { isScheduleEvent, scheduleEventLabel } from "./scheduleEvents";
import { ToolResultView } from "./ToolResultView";
import { WebSettingsPage } from "./WebSettingsPage";
import { WorktreeModal } from "./WorktreeModal";
import { parseToolResult } from "./toolResultContract";
import { groupCompactTimelineItems, summarizeToolCalls } from "./timelineGroups";
import { useAppStore } from "./store";

const SIDEBAR_WIDTH_STORAGE_KEY = "freestudio.sidebarWidth";
const SIDEBAR_COLLAPSED_STORAGE_KEY = "freestudio.sidebarCollapsed";
const SIDEBAR_COLLAPSED_WIDTH = 64;
const SIDEBAR_DEFAULT_WIDTH = 288;
const SIDEBAR_MIN_WIDTH = 220;
const SIDEBAR_MAX_WIDTH = 520;
const MAX_ATTACHED_IMAGES = 4;
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const ACCEPTED_IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);

async function readAutoConnection(): Promise<RuntimeConnectionInfo> {
  if (window.freestudio?.getConnection) {
    return window.freestudio.getConnection();
  }
  const response = await fetch("/__freestudio/dev-connection", { cache: "no-store" });
  const rawText = await response.text();
  let payload: unknown;
  try {
    payload = JSON.parse(rawText);
  } catch {
    throw new Error(
      response.ok
        ? "本地开发连接接口返回了非 JSON 响应，请重启 Web 开发服务器后刷新页面"
        : `无法读取本地运行时连接信息 (HTTP ${response.status})`,
    );
  }
  if (!response.ok) {
    throw new Error(`无法读取本地运行时连接信息 (HTTP ${response.status})`);
  }
  if (
    !payload ||
    typeof payload !== "object" ||
    typeof (payload as RuntimeConnectionInfo).baseUrl !== "string" ||
    typeof (payload as RuntimeConnectionInfo).instanceId !== "string" ||
    typeof (payload as RuntimeConnectionInfo).token !== "string"
  ) {
    throw new Error("本地开发连接响应格式无效");
  }
  return payload as RuntimeConnectionInfo;
}

interface PendingImage {
  id: string;
  data_url: string;
  filename: string;
  mime_type: string;
}

function readImageFile(file: File): Promise<PendingImage> {
  return new Promise((resolve, reject) => {
    if (!ACCEPTED_IMAGE_TYPES.has(file.type)) {
      reject(new Error(`不支持的图片格式：${file.name}（仅支持 PNG/JPEG/WebP/GIF）`));
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      reject(new Error(`图片过大：${file.name}（单张不能超过 5MB）`));
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(`读取图片失败：${file.name}`));
    reader.onload = () => {
      if (typeof reader.result !== "string") {
        reject(new Error(`读取图片失败：${file.name}`));
        return;
      }
      resolve({
        id: `img-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        data_url: reader.result,
        filename: file.name,
        mime_type: file.type,
      });
    };
    reader.readAsDataURL(file);
  });
}

function legacyCopyText(text: string): boolean {
  try {
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.top = "0";
    textarea.style.left = "-9999px";
    textarea.style.opacity = "0";
    const previousFocus = document.activeElement;
    document.body.appendChild(textarea);
    textarea.focus({ preventScroll: true });
    textarea.select();
    textarea.setSelectionRange(0, textarea.value.length);
    let handled = false;
    const onCopy = (event: ClipboardEvent): void => {
      if (!event.clipboardData) {
        return;
      }
      event.clipboardData.setData("text/plain", text);
      event.preventDefault();
      handled = true;
    };
    document.addEventListener("copy", onCopy, true);
    let copied = false;
    try {
      copied = document.execCommand("copy");
    } finally {
      document.removeEventListener("copy", onCopy, true);
      document.body.removeChild(textarea);
      if (previousFocus instanceof HTMLElement) {
        previousFocus.focus({ preventScroll: true });
      }
    }
    return copied || handled;
  } catch {
    return false;
  }
}

async function writeClipboardText(
  text: string,
  client: RuntimeClient | null,
): Promise<boolean> {
  if (window.freestudio?.writeClipboard) {
    try {
      if (await window.freestudio.writeClipboard(text)) {
        return true;
      }
    } catch {
      // Fall through to browser clipboard implementations.
    }
  }
  // Run the synchronous path first so it still has the click's user activation.
  if (legacyCopyText(text)) {
    return true;
  }
  if (client) {
    try {
      if (await client.writeClipboard(text)) {
        return true;
      }
    } catch {
      // Runtime clipboard bridge is only available on loopback connections.
    }
  }
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      return false;
    }
  }
  return false;
}

function formatTokenCount(value: number): string {
  if (value >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(1)}m`;
  }
  if (value >= 10_000) {
    return `${Math.round(value / 1000)}k`;
  }
  if (value >= 1000) {
    return `${(value / 1000).toFixed(1)}k`;
  }
  return String(value);
}

const CONTEXT_BREAKDOWN_META: Array<{ key: string; label: string; colorClass: string }> = [
  { key: "system", label: "系统提示词", colorClass: "system" },
  { key: "tools", label: "工具说明书", colorClass: "tools" },
  { key: "user", label: "用户消息", colorClass: "user" },
  { key: "assistant", label: "助手回复", colorClass: "assistant" },
  { key: "tool_outputs", label: "工具输出", colorClass: "tool-outputs" },
  { key: "summary", label: "历史摘要", colorClass: "summary" },
  { key: "other", label: "其他", colorClass: "other" },
];

function ContextRingButton({ usage }: { usage: ContextUsageApiModel }): ReactElement {
  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const radius = 7;
  const circumference = 2 * Math.PI * radius;
  const percent = Math.min(100, Math.max(0, usage.percent));
  const dashOffset = circumference * (1 - percent / 100);
  const label = formatTokenCount(usage.used_tokens);
  const title = `上下文用量：${usage.used_tokens} / ${usage.context_length} tokens (${usage.percent}%)\n数据来源：${usage.estimated ? "近似估算" : "Provider usage"}\n点击查看上下文成分占比`;

  useEffect(() => {
    if (!open) {
      return;
    }
    function handlePointerDown(event: PointerEvent): void {
      if (!wrapperRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    function handleKeyDown(event: KeyboardEvent): void {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  const breakdown = usage.breakdown ?? {};
  const breakdownTotal = Object.values(breakdown).reduce(
    (sum, value) => sum + (typeof value === "number" ? value : 0),
    0,
  );
  const breakdownItems = CONTEXT_BREAKDOWN_META.filter((item) => (breakdown[item.key] ?? 0) > 0);

  return (
    <div className="context-ring-wrapper" ref={wrapperRef}>
      <button
        type="button"
        className={`context-ring-button context-ring-${usage.level}`}
        title={title}
        aria-label={`上下文用量 ${label}，${usage.percent}%，点击查看成分占比`}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <svg
          className="context-ring"
          width="18"
          height="18"
          viewBox="0 0 18 18"
          aria-hidden="true"
        >
          <circle
            className="context-ring-track"
            cx="9"
            cy="9"
            r={radius}
            fill="none"
            strokeWidth="2"
          />
          <circle
            className="context-ring-progress"
            cx="9"
            cy="9"
            r={radius}
            fill="none"
            strokeWidth="2"
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={dashOffset}
            transform="rotate(-90 9 9)"
          />
        </svg>
        <span className="context-ring-label">{label}</span>
      </button>
      {open ? (
        <div className="context-breakdown-popover" role="dialog" aria-label="上下文成分占比">
          <div className="context-breakdown-header">
            <strong>上下文占用</strong>
            <span>
              {formatTokenCount(usage.used_tokens)} / {formatTokenCount(usage.context_length)} ·{" "}
              {usage.percent}%
            </span>
          </div>
          <div className="context-breakdown-meta">
            来源：{usage.estimated ? "近似估算" : "Provider usage"}
            {usage.compactions > 0 ? ` · 已压缩 ${usage.compactions} 次` : ""}
            {" · "}压缩阈值 {formatTokenCount(usage.compact_tokens)}
          </div>
          <div className="context-breakdown-list">
            {breakdownItems.length === 0 ? (
              <p className="hint">暂无上下文成分数据</p>
            ) : (
              breakdownItems.map((item) => {
                const tokens = breakdown[item.key] ?? 0;
                const share =
                  breakdownTotal > 0
                    ? Math.round((tokens / breakdownTotal) * 1000) / 10
                    : 0;
                return (
                  <div className="context-breakdown-row" key={item.key}>
                    <div className="context-breakdown-row-head">
                      <span
                        className={`context-breakdown-dot context-breakdown-${item.colorClass}`}
                        aria-hidden="true"
                      />
                      <span>{item.label}</span>
                      <span className="context-breakdown-tokens">
                        {formatTokenCount(tokens)} · {share}%
                      </span>
                    </div>
                    <div className="context-breakdown-track" aria-hidden="true">
                      <span
                        className={`context-breakdown-fill context-breakdown-${item.colorClass}`}
                        style={{ width: `${Math.min(100, share)}%` }}
                      />
                    </div>
                  </div>
                );
              })
            )}
          </div>
          <p className="context-breakdown-hint">
            上下文压缩不会由点击此图标触发；如需压缩，请使用 /compact 命令。
          </p>
        </div>
      ) : null}
    </div>
  );
}

function clampSidebarWidth(width: number): number {
  return Math.min(SIDEBAR_MAX_WIDTH, Math.max(SIDEBAR_MIN_WIDTH, Math.round(width)));
}

function initialSidebarWidth(): number {
  try {
    const saved = window.localStorage.getItem(SIDEBAR_WIDTH_STORAGE_KEY);
    const parsed = saved ? Number(saved) : Number.NaN;
    return Number.isFinite(parsed) ? clampSidebarWidth(parsed) : SIDEBAR_DEFAULT_WIDTH;
  } catch {
    return SIDEBAR_DEFAULT_WIDTH;
  }
}

function displaySessionTitle(title: string): string {
  return title.trim() ? title : "新建会话";
}

const TOOL_STATUS_LABELS: Record<string, string> = {
  awaiting_approval: "等待审批",
  pending: "等待执行",
  running: "执行中",
  completed: "已完成",
  failed: "失败",
  rejected: "已拒绝",
  cancelled: "已取消",
};

function toolCategory(toolName: string): string {
  if (
    toolName === "run_command" ||
    toolName === "run_background_command" ||
    toolName === "wait_background_command"
  ) {
    return "shell";
  }
  if (
    toolName.startsWith("browser_") ||
    toolName === "web_fetch" ||
    toolName === "web_search"
  ) {
    return "browser";
  }
  if (
    ["write_file", "edit_file", "delete_file", "move_file", "apply_patch"].includes(toolName)
  ) {
    return "edit";
  }
  if (["ls", "read_file", "glob_search", "grep_search"].includes(toolName)) {
    return "read";
  }
  if (toolName === "write_todos") {
    return "plan";
  }
  if (toolName === "task" || toolName.startsWith("subagent")) {
    return "subagents";
  }
  return "tools";
}

function formatToolResult(result: unknown): string {
  if (result === null || result === undefined) {
    return "";
  }
  if (typeof result === "string") {
    return result;
  }
  if (typeof result === "object") {
    const record = result as Record<string, unknown>;
    if (typeof record.content === "string") {
      return record.content;
    }
  }
  return JSON.stringify(result, null, 2);
}

function IconActionButton({
  tooltip,
  onClick,
  disabled = false,
  children,
}: {
  tooltip: string;
  onClick: () => void;
  disabled?: boolean;
  children: ReactNode;
}): ReactElement {
  return (
    <button
      type="button"
      className="message-action-button"
      aria-label={tooltip}
      data-tooltip={tooltip}
      disabled={disabled}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

function EditActionIcon(): ReactElement {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M11.2 2.8l2 2L5.4 12.6l-2.6.6.6-2.6 7.8-7.8z" />
      <path d="M9.8 4.2l2 2" />
    </svg>
  );
}

function UndoActionIcon(): ReactElement {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M5.5 3.8L2.5 6.8l3 3" />
      <path d="M2.8 6.8h6.4a3.8 3.8 0 1 1 0 7.6H6.5" />
    </svg>
  );
}

function CopyRawButton({
  text,
  tooltip,
  align,
  client,
  extraActions,
}: {
  text: string;
  tooltip: string;
  align: "left" | "right";
  client: RuntimeClient | null;
  extraActions?: ReactNode;
}): ReactElement {
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const [manualOpen, setManualOpen] = useState(false);
  const manualTextareaRef = useRef<HTMLTextAreaElement | null>(null);
  const currentTooltip =
    copyState === "copied" ? "已复制" : copyState === "failed" ? "复制失败" : tooltip;

  useEffect(() => {
    if (!manualOpen) {
      return;
    }
    const textarea = manualTextareaRef.current;
    if (textarea) {
      textarea.focus();
      textarea.select();
    }
  }, [manualOpen]);

  async function copyText(): Promise<void> {
    const copied = await writeClipboardText(text, client);
    setCopyState(copied ? "copied" : "failed");
    if (!copied) {
      setManualOpen(true);
    }
    window.setTimeout(() => setCopyState("idle"), copied ? 1500 : 1800);
  }

  function selectManualText(): void {
    const textarea = manualTextareaRef.current;
    if (textarea) {
      textarea.focus();
      textarea.select();
    }
  }

  return (
    <>
      <div className={`message-actions message-actions-${align}`}>
        <button
          type="button"
          className={`message-action-button${copyState === "failed" ? " failed" : ""}`}
          aria-label={currentTooltip}
          data-tooltip={currentTooltip}
          onClick={() => void copyText()}
        >
          {copyState === "copied" ? (
            <svg
              width="14"
              height="14"
              viewBox="0 0 16 16"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M3 8.5l3 3 7-7" />
            </svg>
          ) : (
            <svg
              width="14"
              height="14"
              viewBox="0 0 16 16"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.4"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <rect x="5.5" y="5.5" width="8" height="8" rx="1.2" />
              <path d="M10.5 3.5V3a1 1 0 0 0-1-1H3a1 1 0 0 0-1 1v6.5a1 1 0 0 0 1 1h.5" />
            </svg>
          )}
        </button>
        {extraActions}
      </div>
      {manualOpen ? (
        <Modal
          title={tooltip}
          onClose={() => {
            setManualOpen(false);
          }}
        >
          <div className="manual-copy">
            <p className="hint">
              当前浏览器禁止网页自动写入剪贴板，内容已全选，请按 Ctrl+C（macOS 为 Cmd+C）复制。
            </p>
            <textarea
              ref={manualTextareaRef}
              className="manual-copy-textarea"
              readOnly
              rows={12}
              value={text}
              aria-label={tooltip}
            />
            <div className="modal-actions">
              <button type="button" onClick={() => selectManualText()}>
                全选
              </button>
              <button
                type="button"
                className="secondary"
                onClick={() => setManualOpen(false)}
              >
                关闭
              </button>
            </div>
          </div>
        </Modal>
      ) : null}
    </>
  );
}

function ToolCallGroup({
  calls,
  children,
  onOpen,
}: {
  calls: ToolCallApiModel[];
  children: SubagentSessionApiModel[];
  onOpen: (sessionId: string) => void;
}): ReactElement {
  const [open, setOpen] = useState(false);
  const summaryParts = summarizeToolCalls(calls);
  const activeCall = calls.find(
    (call) =>
      call.status === "running" || call.status === "pending" || call.status === "awaiting_approval",
  );
  return (
    <details
      className={activeCall ? "tool-call-group active" : "tool-call-group"}
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>
        <span className="tool-call-group-summary">
          {summaryParts.map((part, index) => (
            <span key={`${part}-${index}`}>
              {index > 0 ? " · " : ""}
              {part}
            </span>
          ))}
        </span>
        {activeCall ? (
          <span className="tool-call-group-active">
            <span className="activity-spinner" aria-hidden="true" />
            {activeCall.tool_name}
          </span>
        ) : null}
      </summary>
      <div className="tool-call-group-list">
        {calls.map((call) =>
          call.tool_name === "subagent" || call.tool_name === "task" ? (
            <SubagentToolCallCard
              key={`tool-${call.id}`}
              call={call}
              children={children}
              onOpen={onOpen}
            />
          ) : (
            <ToolCallCard key={`tool-compact-${call.id}`} call={call} defaultOpen={false} />
          ),
        )}
      </div>
    </details>
  );
}

function ToolCallCard({
  call,
  defaultOpen = false,
}: {
  call: ToolCallApiModel;
  defaultOpen?: boolean;
}): ReactElement {
  const category = toolCategory(call.tool_name);
  const statusLabel = TOOL_STATUS_LABELS[call.status] ?? call.status;
  const resultText = formatToolResult(call.result);
  const parsedResult = parseToolResult(call.result);
  const source =
    parsedResult.render && typeof parsedResult.render.payload["source"] === "string"
      ? parsedResult.render.payload["source"]
      : "";
  return (
    <details className={`tool-call-card tool-status-${call.status}`} open={defaultOpen}>
      <summary>
        <span className={`tool-category tool-category-${category}`}>{category}</span>
        <strong>{call.tool_name}</strong>
        {source ? <span className="tool-source-badge">{source}</span> : null}
        <span className={`tool-status tool-status-${call.status}`}>{statusLabel}</span>
      </summary>
      <div className="tool-call-body">
        <div>
          <span className="tool-call-label">参数</span>
          <pre>{JSON.stringify(call.args, null, 2)}</pre>
        </div>
        <ToolResultView result={call.result} fallbackContent={resultText} />
      </div>
    </details>
  );
}

function subagentFallbackStatus(call: ToolCallApiModel): SubagentStatusInfo {
  if (call.status === "completed") {
    return { label: "已完成", tone: "completed" };
  }
  if (call.status === "failed" || call.status === "rejected") {
    return { label: "失败", tone: "failed" };
  }
  if (call.status === "cancelled") {
    return { label: "已取消", tone: "cancelled" };
  }
  if (call.status === "running") {
    return { label: "运行中", tone: "running" };
  }
  if (call.status === "awaiting_approval") {
    return { label: "等待审批", tone: "waiting" };
  }
  return { label: "准备中", tone: "idle" };
}

function SubagentToolCallCard({
  call,
  children,
  onOpen,
}: {
  call: ToolCallApiModel;
  children: SubagentSessionApiModel[];
  onOpen: (sessionId: string) => void;
}): ReactElement {
  const child = matchSubagentChild(call, children);
  const statusInfo = child ? subagentStatusInfo(child) : subagentFallbackStatus(call);
  const description = subagentDescription(call, child);
  const agentType = subagentAgentType(call, child);
  const prompt = subagentPrompt(call);
  const resultText = formatToolResult(call.result);
  const summary = child?.summary?.trim() ?? "";
  const errorText =
    child?.last_run_error ?? (call.status === "failed" ? resultText : "");
  return (
    <section
      className={`subagent-card subagent-card-${statusInfo.tone}`}
      data-tool-call-id={call.id}
      aria-label={`子智能体任务 ${description}`}
    >
      <div className="subagent-card-head">
        <span className="tool-category tool-category-subagents">subagents</span>
        <strong>子智能体 · {agentType}</strong>
        <span className={`subagent-status subagent-status-${statusInfo.tone}`}>
          {statusInfo.tone === "running" || statusInfo.tone === "waiting" ? (
            <span className="activity-spinner" aria-hidden="true" />
          ) : null}
          {statusInfo.label}
        </span>
      </div>
      <div className="subagent-card-desc">{description}</div>
      {child?.status === "waiting_input" ? (
        <div className="subagent-card-alert">
          子智能体正在等待审批或回答，请在主会话中处理（子会话不直接接收人工交互）。
        </div>
      ) : null}
      {summary ? (
        <div className="subagent-card-summary markdown-message">
          <Markdown content={summary} />
        </div>
      ) : null}
      {errorText ? <div className="subagent-card-error">{errorText}</div> : null}
      {prompt ? (
        <details className="subagent-card-details">
          <summary>任务提示词</summary>
          <pre>{prompt}</pre>
        </details>
      ) : null}
      {!child && resultText ? (
        <details className="subagent-card-details">
          <summary>工具结果</summary>
          <pre>{resultText}</pre>
        </details>
      ) : null}
      <div className="subagent-card-actions">
        {child ? (
          <button
            type="button"
            className="secondary"
            onClick={() => onOpen(child.id)}
          >
            打开子会话
          </button>
        ) : null}
        {child ? <span className="subagent-card-id">{child.id}</span> : null}
      </div>
    </section>
  );
}

function SubagentReportCard({
  message,
  onOpen,
}: {
  message: MessageApiModel;
  onOpen: (sessionId: string) => void;
}): ReactElement {
  const content = message.content as MessageApiModel["content"] & {
    child_session_id?: string;
    agent?: string;
    description?: string;
    state?: string;
  };
  const tone =
    content.state === "failed"
      ? "failed"
      : content.state === "cancelled"
        ? "cancelled"
        : "completed";
  const label =
    tone === "failed" ? "失败" : tone === "cancelled" ? "已取消" : "已完成";
  return (
    <section
      className={`subagent-report-message subagent-report-${tone}`}
      aria-label="子智能体回报"
    >
      <div className="subagent-card-head">
        <span className="tool-category tool-category-subagents">subagents</span>
        <strong>子智能体回报 · {content.agent ?? "subagent"}</strong>
        <span className={`subagent-status subagent-status-${tone}`}>{label}</span>
      </div>
      {content.description ? (
        <div className="subagent-card-desc">{content.description}</div>
      ) : null}
      <div className="subagent-report-body markdown-message">
        <Markdown content={content.text ?? ""} />
      </div>
      {content.child_session_id ? (
        <div className="subagent-card-actions">
          <button
            type="button"
            className="secondary"
            onClick={() => onOpen(content.child_session_id ?? "")}
          >
            查看子会话
          </button>
        </div>
      ) : null}
    </section>
  );
}

function SubagentActivityBar({
  children,
  onOpen,
}: {
  children: SubagentSessionApiModel[];
  onOpen: (sessionId: string) => void;
}): ReactElement | null {
  const active = children.filter(
    (child) =>
      child.status === "running" ||
      child.status === "waiting_input" ||
      child.status === "error" ||
      child.last_run_status === "failed",
  );
  if (active.length === 0) {
    return null;
  }
  return (
    <div className="subagent-activity-bar" role="status" aria-label="子智能体活动">
      <span className="subagent-activity-title">子智能体</span>
      <div className="subagent-activity-list">
        {active.map((child) => {
          const info = subagentStatusInfo(child);
          return (
            <button
              key={child.id}
              type="button"
              className={`subagent-activity-item subagent-activity-${info.tone}`}
              title={`打开子会话：${displaySessionTitle(child.title)}`}
              onClick={() => onOpen(child.id)}
            >
              <span
                className={`session-status-dot session-status-${child.status}`}
                aria-hidden="true"
              />
              <strong>{child.subagent_type ?? "subagent"}</strong>
              <span className="subagent-activity-desc">
                {displaySessionTitle(child.title)}
              </span>
              <small>{info.label}</small>
            </button>
          );
        })}
      </div>
    </div>
  );
}

export function App(): ReactElement {
  const client = useAppStore((state) => state.client);
  const status = useAppStore((state) => state.status);
  const error = useAppStore((state) => state.error);
  const alertMessage = useAppStore((state) => state.alertMessage);
  const clearAlert = useAppStore((state) => state.clearAlert);
  const templates = useAppStore((state) => state.templates);
  const agents = useAppStore((state) => state.agents);
  const providers = useAppStore((state) => state.providers);
  const selectedProviderId = useAppStore((state) => state.selectedProviderId);
  const loadProviders = useAppStore((state) => state.loadProviders);
  const selectProvider = useAppStore((state) => state.selectProvider);
  const sessions = useAppStore((state) => state.sessions);
  const activeAgentId = useAppStore((state) => state.activeAgentId);
  const activeSessionId = useAppStore((state) => state.activeSessionId);
  const currentSession = useAppStore((state) => state.currentSession);
  const children = useAppStore((state) => state.children);
  const workspace = useAppStore((state) => state.workspace);
  const workspaceCommands = useAppStore((state) => state.workspaceCommands);
  const refreshWorkspace = useAppStore((state) => state.refreshWorkspace);
  const messages = useAppStore((state) => state.messages);
  const toolCalls = useAppStore((state) => state.toolCalls);
  const events = useAppStore((state) => state.events);
  const interactions = useAppStore((state) => state.interactions);
  const contextUsage = useAppStore((state) => state.contextUsage);
  const sessionModel = useAppStore((state) => state.sessionModel);
  const remoteConfirm = useAppStore((state) => state.remoteConfirm);
  const toolValidationAlert = useAppStore((state) => state.toolValidationAlert);
  const runActivity = useAppStore((state) => state.runActivity);
  const streamDraft = useAppStore((state) => state.streamDraft);
  const revert = useAppStore((state) => state.revert);
  const sending = useAppStore((state) => state.sending);
  const stopping = useAppStore((state) => state.stopping);
  const connect = useAppStore((state) => state.connect);
  const refreshAgents = useAppStore((state) => state.refreshAgents);
  const selectAgent = useAppStore((state) => state.selectAgent);
  const createAgent = useAppStore((state) => state.createAgent);
  const deleteAgent = useAppStore((state) => state.deleteAgent);
  const createSession = useAppStore((state) => state.createSession);
  const renameSession = useAppStore((state) => state.renameSession);
  const deleteSession = useAppStore((state) => state.deleteSession);
  const selectSession = useAppStore((state) => state.selectSession);
  const sendPrompt = useAppStore((state) => state.sendPrompt);
  const setSessionModel = useAppStore((state) => state.setSessionModel);
  const confirmRemoteSend = useAppStore((state) => state.confirmRemoteSend);
  const cancelRemoteConfirm = useAppStore((state) => state.cancelRemoteConfirm);
  const clearToolValidationAlert = useAppStore((state) => state.clearToolValidationAlert);
  const cancelRun = useAppStore((state) => state.cancelRun);
  const compactContext = useAppStore((state) => state.compactContext);
  const stageRevert = useAppStore((state) => state.stageRevert);
  const clearRevert = useAppStore((state) => state.clearRevert);
  const commitRevert = useAppStore((state) => state.commitRevert);
  const undoSnapshot = useAppStore((state) => state.undoSnapshot);
  const redoSnapshot = useAppStore((state) => state.redoSnapshot);
  const runUserShell = useAppStore((state) => state.runUserShell);
  const askSideQuestion = useAppStore((state) => state.askSideQuestion);
  const replyInteraction = useAppStore((state) => state.replyInteraction);

  const [baseUrl, setBaseUrl] = useState("http://127.0.0.1:20001");
  const [instanceId, setInstanceId] = useState("");
  const [token, setToken] = useState("");
  const [prompt, setPrompt] = useState("");
  const [pendingImages, setPendingImages] = useState<PendingImage[]>([]);
  const [imageError, setImageError] = useState<string | null>(null);
  const [plusMenuOpen, setPlusMenuOpen] = useState(false);
  const [slashIndex, setSlashIndex] = useState(0);
  const [atMatches, setAtMatches] = useState<Array<{ path: string; name: string }>>([]);
  const [atIndex, setAtIndex] = useState(0);
  const [sideAnswer, setSideAnswer] = useState<{ question: string; answer: string } | null>(null);
  const [worktreeModalOpen, setWorktreeModalOpen] = useState(false);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);
  const [delivery, setDelivery] = useState<"queue" | "steer">("queue");
  const [timelinePresetId, setTimelinePresetId] = useState<TimelinePreset>(() =>
    loadTimelinePreset(),
  );
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const activeConnectionRef = useRef<RuntimeConnectionInfo | null>(null);
  const connectionSourceRef = useRef<"auto" | "manual">("auto");
  const plusMenuRef = useRef<HTMLDivElement | null>(null);
  const [initPhase, setInitPhase] = useState("正在启动本地运行时并读取实例信息...");
  const [bootstrapAttempt, setBootstrapAttempt] = useState(0);
  const [activeView, setActiveView] = useState<"agents" | "settings" | "schedules">("agents");
  const [settingsTab, setSettingsTab] = useState<"models" | "web" | "storage">("models");
  const [storageSection, setStorageSection] = useState<"directory" | "cleanup" | "credentials" | "sync">("directory");
  const [showCreateAgent, setShowCreateAgent] = useState(false);
  const [showImportAgent, setShowImportAgent] = useState(false);
  const [exportAgentId, setExportAgentId] = useState<string | null>(null);
  const [editAgentId, setEditAgentId] = useState<string | null>(null);
  const [editAgentInitialTab, setEditAgentInitialTab] = useState<AgentEditTab>("basic");
  const [editAgentInitialExtensionSection, setEditAgentInitialExtensionSection] =
    useState<ExtensionSection>("skills");
  const [deleteAgentId, setDeleteAgentId] = useState<string | null>(null);
  const [deletingAgent, setDeletingAgent] = useState(false);
  const [renameSessionId, setRenameSessionId] = useState<string | null>(null);
  const [deleteSessionId, setDeleteSessionId] = useState<string | null>(null);
  const [sidebarWidth, setSidebarWidth] = useState<number>(initialSidebarWidth);
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(SIDEBAR_COLLAPSED_STORAGE_KEY) === "true";
    } catch {
      return false;
    }
  });
  const messageListRef = useRef<HTMLElement | null>(null);
  const stickToBottomRef = useRef(true);
  const autoBootstrap = Boolean(window.freestudio?.getConnection) || import.meta.env.DEV;

  const slashQuery = slashCommandQuery(prompt);
  const slashMatches = filterSlashCommands(slashQuery, workspaceCommands);
  const enabledSlashMatches = slashMatches.filter((command) => !command.disabled);
  const showSlashMenu =
    slashQuery !== null && slashMatches.length > 0 && interactions.length === 0;
  const boundedSlashIndex =
    enabledSlashMatches.length > 0 ? Math.min(slashIndex, enabledSlashMatches.length - 1) : 0;
  const atTokenMatch = /(?:^|\s)@([^\s@]*)$/.exec(prompt);
  const atQuery = atTokenMatch ? (atTokenMatch[1] ?? "") : null;
  const showAtMenu =
    atQuery !== null &&
    Boolean(activeSessionId) &&
    interactions.length === 0 &&
    !sending &&
    currentSession?.status !== "running" &&
    !prompt.trimStart().startsWith("/");
  const boundedAtIndex =
    atMatches.length > 0 ? Math.min(atIndex, atMatches.length - 1) : 0;

  useEffect(() => {
    setSlashIndex(0);
  }, [slashQuery]);

  useEffect(() => {
    setAtIndex(0);
  }, [atQuery]);

  useEffect(() => {
    if (!showAtMenu || !client || !activeSessionId) {
      setAtMatches([]);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(() => {
      void client
        .listWorkspaceFiles(activeSessionId, atQuery ?? "", 8)
        .then((files) => {
          if (!cancelled) {
            setAtMatches(files);
          }
        })
        .catch(() => {
          if (!cancelled) {
            setAtMatches([]);
          }
        });
    }, 80);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [showAtMenu, atQuery, client, activeSessionId]);

  useEffect(() => {
    function handlePaletteShortcut(event: KeyboardEvent): void {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        if (document.querySelector(".modal-backdrop")) {
          return;
        }
        event.preventDefault();
        setCommandPaletteOpen(true);
      }
    }
    window.addEventListener("keydown", handlePaletteShortcut);
    return () => window.removeEventListener("keydown", handlePaletteShortcut);
  }, []);

  useEffect(() => {
    if (!plusMenuOpen) {
      return;
    }
    function handlePointerDown(event: PointerEvent): void {
      if (!plusMenuRef.current?.contains(event.target as Node)) {
        setPlusMenuOpen(false);
      }
    }
    function handleKeyDown(event: KeyboardEvent): void {
      if (event.key === "Escape") {
        setPlusMenuOpen(false);
      }
    }
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [plusMenuOpen]);

  useEffect(() => {
    function handleImageShortcut(event: KeyboardEvent): void {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "u") {
        return;
      }
      if (
        !activeSessionId ||
        interactions.length > 0 ||
        pendingImages.length >= MAX_ATTACHED_IMAGES
      ) {
        return;
      }
      if (document.querySelector(".modal-backdrop")) {
        return;
      }
      event.preventDefault();
      fileInputRef.current?.click();
    }
    window.addEventListener("keydown", handleImageShortcut);
    return () => window.removeEventListener("keydown", handleImageShortcut);
  }, [activeSessionId, sending, interactions.length, pendingImages.length]);

  useEffect(() => {
    try {
      window.localStorage.setItem(SIDEBAR_WIDTH_STORAGE_KEY, String(sidebarWidth));
    } catch {
      // Ignore storage failures (e.g. restricted origins); resizing still works in-session.
    }
  }, [sidebarWidth]);

  useEffect(() => {
    try {
      window.localStorage.setItem(SIDEBAR_COLLAPSED_STORAGE_KEY, String(sidebarCollapsed));
    } catch {
      // Ignore storage failures; collapsing still works in-session.
    }
  }, [sidebarCollapsed]);

  function startSidebarResize(event: ReactPointerEvent<HTMLDivElement>): void {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = sidebarWidth;
    const previousCursor = document.body.style.cursor;
    const previousUserSelect = document.body.style.userSelect;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    const handleMove = (moveEvent: PointerEvent): void => {
      setSidebarWidth(clampSidebarWidth(startWidth + moveEvent.clientX - startX));
    };
    const handleUp = (): void => {
      document.body.style.cursor = previousCursor;
      document.body.style.userSelect = previousUserSelect;
      window.removeEventListener("pointermove", handleMove);
      window.removeEventListener("pointerup", handleUp);
      window.removeEventListener("pointercancel", handleUp);
    };
    window.addEventListener("pointermove", handleMove);
    window.addEventListener("pointerup", handleUp);
    window.addEventListener("pointercancel", handleUp);
  }

  function handleSidebarResizeKey(event: ReactKeyboardEvent<HTMLDivElement>): void {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      setSidebarWidth((current) => clampSidebarWidth(current - 16));
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      setSidebarWidth((current) => clampSidebarWidth(current + 16));
    } else if (event.key === "Home") {
      event.preventDefault();
      setSidebarWidth(SIDEBAR_MIN_WIDTH);
    } else if (event.key === "End") {
      event.preventDefault();
      setSidebarWidth(SIDEBAR_MAX_WIDTH);
    }
  }

  useEffect(() => {
    if (!autoBootstrap) {
      return;
    }
    let cancelled = false;
    setInitPhase("正在启动本地运行时并读取实例信息...");
    void (async () => {
      try {
        const connection = await readAutoConnection();
        if (cancelled) {
          return;
        }
        setInitPhase("正在校验实例身份并加载智能体与模板...");
        if (await connect(connection)) {
          activeConnectionRef.current = connection;
          connectionSourceRef.current = "auto";
        }
      } catch (caught) {
        if (!cancelled) {
          useAppStore.setState({
            error: caught instanceof Error ? caught.message : String(caught),
          });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [autoBootstrap, connect, bootstrapAttempt]);

  useEffect(() => {
    stickToBottomRef.current = true;
    setPendingImages([]);
    setImageError(null);
    setPlusMenuOpen(false);
    setPrompt("");
  }, [activeSessionId]);

  useEffect(() => {
    resizeComposerTextarea(textareaRef.current);
  }, [activeSessionId, client, prompt]);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) {
      return;
    }
    const resize = (): void => resizeComposerTextarea(textarea);
    const parent = textarea.parentElement;
    const observer =
      typeof ResizeObserver !== "undefined" && parent ? new ResizeObserver(resize) : null;
    if (observer && parent) {
      observer.observe(parent);
    }
    window.addEventListener("resize", resize);
    resize();
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", resize);
    };
  }, [activeSessionId, client, sidebarWidth]);

  useEffect(() => {
    const list = messageListRef.current;
    if (!list || !stickToBottomRef.current) {
      return;
    }
    list.scrollTop = list.scrollHeight;
  }, [
    activeSessionId,
    messages,
    toolCalls,
    interactions,
    streamDraft?.text,
    streamDraft?.reasoning,
    runActivity?.phase,
  ]);

  async function ensureBrowser(): Promise<void> {
    if (!client || !activeSessionId) {
      useAppStore.setState({
        alertMessage: "请先连接 runtime 并选择或创建一个会话。",
      });
      return;
    }
    try {
      if (window.freestudio?.openBrowser) {
        const opened = await window.freestudio.openBrowser(activeSessionId);
        if (!opened) {
          throw new Error("桌面端未能打开内置浏览器");
        }
        return;
      }
      await client.ensureBrowser(activeSessionId);
    } catch (error) {
      useAppStore.setState({
        alertMessage: `无法自动启动当前会话的 Chromium：${error instanceof Error ? error.message : String(error)}`,
      });
    }
  }

  async function handleStorageMigrated(result: StorageMigrateApiModel): Promise<void> {
    let lastError: unknown = null;
    for (let attempt = 0; attempt < 60; attempt += 1) {
      try {
        const connection =
          connectionSourceRef.current === "auto"
            ? await readAutoConnection()
            : activeConnectionRef.current;
        if (!connection) {
          throw new Error("未找到当前 runtime 连接信息");
        }
        const probe = new RuntimeClient(connection);
        await probe.health();
        const currentStorage = await probe.getStorage();
        if (currentStorage.storageDir !== result.storageDir) {
          throw new Error("runtime 尚未加载新存储目录");
        }
        if (!(await connect(connection))) {
          throw new Error("runtime 重启后连接验证失败");
        }
        activeConnectionRef.current = connection;
        return;
      } catch (caught) {
        lastError = caught;
      }
      await new Promise<void>((resolve) => {
        setTimeout(resolve, 500);
      });
    }
    throw lastError instanceof Error
      ? lastError
      : new Error("runtime 自动重启后无法恢复连接");
  }

  function handleManualConnect(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const currentToken = token;
    setToken("");
    const connection = { baseUrl, instanceId, token: currentToken };
    void (async () => {
      if (await connect(connection)) {
        activeConnectionRef.current = connection;
        connectionSourceRef.current = "manual";
      }
    })();
  }

  async function addImageFiles(files: File[]): Promise<void> {
    setImageError(null);
    const remaining = MAX_ATTACHED_IMAGES - pendingImages.length;
    if (remaining <= 0) {
      setImageError(`最多只能添加 ${MAX_ATTACHED_IMAGES} 张图片`);
      return;
    }
    if (files.length > remaining) {
      setImageError(`最多只能添加 ${MAX_ATTACHED_IMAGES} 张图片，已忽略超出部分`);
    }
    const selected = files.slice(0, remaining);
    if (selected.length === 0) {
      return;
    }
    try {
      const loaded = await Promise.all(selected.map(readImageFile));
      setPendingImages((current) => [...current, ...loaded].slice(0, MAX_ATTACHED_IMAGES));
    } catch (caught) {
      setImageError(caught instanceof Error ? caught.message : String(caught));
    }
  }

  function handleImageInputChange(event: ReactChangeEvent<HTMLInputElement>): void {
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    void addImageFiles(files);
  }

  function handleComposerPaste(event: ReactClipboardEvent<HTMLTextAreaElement>): void {
    const files = Array.from(event.clipboardData.files ?? []).filter((file) =>
      file.type.startsWith("image/"),
    );
    if (files.length > 0) {
      event.preventDefault();
      void addImageFiles(files);
    }
  }

  async function executeSlashCommand(commandName: string, args = ""): Promise<void> {
    setPlusMenuOpen(false);
    setSlashIndex(0);
    setImageError(null);
    if (commandName === "help") {
      const lines = [
        "可用斜杠命令：",
        "/new  新建一个空白会话",
        "/stop  停止当前运行中的任务",
        "/compact  手动压缩当前会话上下文",
        "/model [模型ID或名称]  查看或切换当前会话模型",
        "/undo  撤销上一个文件步骤快照",
        "/redo  重做被撤销的文件步骤快照",
        "/btw 问题  侧问（不写入会话历史）",
        "/help  查看可用命令",
      ];
      if (workspaceCommands.length > 0) {
        lines.push("", "工作区命令（.freestudio/commands）：");
        for (const command of workspaceCommands) {
          lines.push(`/${command.name}  ${command.description}`);
        }
      }
      useAppStore.setState({ alertMessage: lines.join("\n") });
      return;
    }
    if (commandName === "model") {
      const options = sessionModel?.options ?? [];
      if (!args) {
        useAppStore.setState({
          alertMessage:
            options.length === 0
              ? "当前 Agent 没有可用模型。"
              : [
                  "可用模型：",
                  ...options.map(
                    (option) =>
                      `${option.id === sessionModel?.model_pk ? "*" : " "} ${option.display_name}（${option.model_id} · ${option.provider_name} · ${option.is_local ? "本地" : "远程"}）`,
                  ),
                  "",
                  "用法：/model 模型ID 或 /model 显示名称",
                ].join("\n"),
        });
        return;
      }
      const normalized = args.toLowerCase();
      const match =
        options.find((option) => option.id === args) ??
        options.find((option) => option.model_id.toLowerCase() === normalized) ??
        options.find((option) => option.display_name.toLowerCase() === normalized);
      if (!match) {
        useAppStore.setState({ alertMessage: `未找到模型：${args}` });
        return;
      }
      await setSessionModel(match.id);
      return;
    }
    setPendingImages([]);
    if (commandName === "new") {
      await createSession();
      return;
    }
    if (commandName === "stop") {
      await cancelRun();
      return;
    }
    if (commandName === "compact") {
      await compactContext();
      return;
    }
    if (commandName === "undo") {
      await undoSnapshot();
      return;
    }
    if (commandName === "redo") {
      await redoSnapshot();
      return;
    }
    if (commandName === "btw") {
      const question = args.trim();
      if (!question) {
        useAppStore.setState({ alertMessage: "用法：/btw 你的问题" });
        return;
      }
      const result = await askSideQuestion(question);
      if (result) {
        setSideAnswer({ question, answer: result.answer });
      }
    }
  }

  function selectAtReference(path: string): void {
    setPrompt((current) =>
      current.replace(/(^|\s)@([^\s@]*)$/, (_match, prefix: string) => `${prefix}@${path} `),
    );
    setAtMatches([]);
    setAtIndex(0);
    textareaRef.current?.focus();
  }

  function insertAtReference(): void {
    setPrompt((current) => {
      if (!current) return "@";
      return current.endsWith(" ") ? `${current}@` : `${current} @`;
    });
    textareaRef.current?.focus();
  }

  function insertShellShortcut(): void {
    setPrompt("! ");
    textareaRef.current?.focus();
  }

  function fillSlashCommand(commandName: string): void {
    setPrompt(slashCommandDraft(commandName));
    setSlashIndex(0);
    textareaRef.current?.focus();
  }

  async function handleEditResend(message: MessageApiModel): Promise<void> {
    if (!activeSessionId || sending) {
      return;
    }
    const staged = await stageRevert(message.id);
    if (!staged) {
      return;
    }
    setPrompt(staged.prompt_text ?? message.content.text ?? "");
    const images = message.content.images ?? [];
    setPendingImages(
      images.length > 0
        ? images.map((image, index) => ({
            id: `revert-${Date.now()}-${index}`,
            data_url: image.data_url,
            filename: image.filename ?? `image-${index + 1}`,
            mime_type: image.mime_type ?? "image/png",
          }))
        : [],
    );
    setImageError(null);
    setPlusMenuOpen(false);
    textareaRef.current?.focus();
  }

  async function handleUndoMessage(message: MessageApiModel): Promise<void> {
    if (!activeSessionId || sending) {
      return;
    }
    await stageRevert(message.id);
  }

  async function handleCommitRevert(): Promise<void> {
    const ok = await commitRevert();
    if (ok) {
      setPrompt("");
      setPendingImages([]);
      setImageError(null);
    }
  }

  async function handleCancelRevert(): Promise<void> {
    await clearRevert();
  }

  function handleCancelRemoteConfirm(): void {
    const pending = remoteConfirm;
    cancelRemoteConfirm();
    if (!pending) {
      return;
    }
    setPrompt(pending.content);
    setPendingImages(
      pending.images.map((image, index) => ({
        id: `remote-cancel-${Date.now()}-${index}`,
        data_url: image.data_url,
        filename: image.filename ?? `image-${index + 1}`,
        mime_type: "image/png",
      })),
    );
    setImageError(null);
    textareaRef.current?.focus();
  }

  function handleComposerKeyDown(event: ReactKeyboardEvent<HTMLTextAreaElement>): void {
    if (showAtMenu) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (atMatches.length === 0) return;
        const step = event.key === "ArrowDown" ? 1 : -1;
        setAtIndex((boundedAtIndex + step + atMatches.length) % atMatches.length);
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        setPrompt((current) => current.replace(/(^|\s)@([^\s@]*)$/, "$1"));
        return;
      }
      if (event.key === "Tab" || (event.key === "Enter" && !event.shiftKey)) {
        const selected = atMatches[boundedAtIndex];
        if (selected) {
          event.preventDefault();
          selectAtReference(selected.path);
          return;
        }
      }
    }
    if (!showSlashMenu) {
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (enabledSlashMatches.length === 0) {
        return;
      }
      const step = event.key === "ArrowDown" ? 1 : -1;
      setSlashIndex(
        (boundedSlashIndex + step + enabledSlashMatches.length) % enabledSlashMatches.length,
      );
      return;
    }
    if (event.key === "Tab") {
      const selected = enabledSlashMatches[boundedSlashIndex];
      if (selected) {
        event.preventDefault();
        fillSlashCommand(selected.name);
      }
      return;
    }
    if (event.key === "Enter" && !event.shiftKey) {
      const selected = enabledSlashMatches[boundedSlashIndex];
      if (selected) {
        event.preventDefault();
        fillSlashCommand(selected.name);
      }
    }
  }

  async function handleSendPrompt(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    const content = prompt.trim();
    const parsedSlashCommand = parseSlashCommand(content);
    if (parsedSlashCommand && pendingImages.length === 0) {
      const commandName = parsedSlashCommand.name;
      if (!commandName) {
        return;
      }
      const definition = SLASH_COMMANDS.find((command) => command.name === commandName);
      if (definition) {
        if (definition.disabled) {
          setPrompt("");
          useAppStore.setState({
            alertMessage: `/${commandName} 将在第二批功能中提供，当前尚未启用。`,
          });
          return;
        }
        if (runBusy && commandName !== "stop" && commandName !== "help" && commandName !== "model") {
          useAppStore.setState({
            alertMessage: "当前任务运行中，仅支持 /stop、/help、/model，或直接发送消息加入队列。",
          });
          return;
        }
        setPrompt("");
        await executeSlashCommand(commandName, parsedSlashCommand.args);
        return;
      }
      if (!client || !activeSessionId) {
        setPrompt("");
        useAppStore.setState({
          alertMessage: `未知命令：/${commandName}\n输入 / 查看可用斜杠命令。`,
        });
        return;
      }
      const previousPrompt = prompt;
      setPrompt("");
      try {
        const expanded = await client.expandWorkspaceCommand(
          activeSessionId,
          commandName,
          parsedSlashCommand.args,
        );
        const result = await sendPrompt(
          expanded.prompt,
          [],
          { delivery: runBusy ? delivery : "queue" },
        );
        if (result === "failed") {
          setPrompt(previousPrompt);
        }
      } catch (caught) {
        setPrompt(previousPrompt);
        const message = caught instanceof Error ? caught.message : String(caught);
        useAppStore.setState({
          alertMessage: `无法执行工作区命令 /${commandName}：${message}`,
        });
      }
      return;
    }
    if (content.startsWith("!") && pendingImages.length === 0) {
      if (runBusy) {
        useAppStore.setState({
          alertMessage: "当前任务运行中，请等待完成后再执行 ! Shell 快捷命令。",
        });
        return;
      }
      const command = content.slice(1).trim();
      setPrompt("");
      if (command) {
        await runUserShell(command);
      }
      return;
    }
    if (!content && pendingImages.length === 0) {
      return;
    }
    const images = pendingImages.map((image) => ({
      data_url: image.data_url,
      filename: image.filename,
    }));
    const previousPrompt = prompt;
    const previousImages = pendingImages;
    setPrompt("");
    setPendingImages([]);
    setImageError(null);
    const result = await sendPrompt(content, images, { delivery: runBusy ? delivery : "queue" });
    if (result === "failed") {
      setPrompt(previousPrompt);
      setPendingImages(previousImages);
    }
  }

  if (!client && autoBootstrap) {
    return (
      <InitializationScreen
        phase={initPhase}
        error={error}
        onRetry={() => {
          useAppStore.setState({ error: null, status: "正在重新初始化..." });
          setInitPhase("正在重新启动本地运行时...");
          setBootstrapAttempt((attempt) => attempt + 1);
        }}
      />
    );
  }

  if (!client) {
    return (
      <div className="app">
        <header>
          <h1>freestudio</h1>
          <span>{status}</span>
        </header>
        <form className="connection-form" onSubmit={handleManualConnect}>
          <h2>连接本地 Runtime</h2>
          <label>
            Base URL
            <input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} required />
          </label>
          <label>
            Instance UUID
            <input
              value={instanceId}
              onChange={(event) => setInstanceId(event.target.value)}
              required
            />
          </label>
          <label>
            Token
            <input
              type="password"
              value={token}
              onChange={(event) => setToken(event.target.value)}
              required
            />
          </label>
          {error ? <p className="error">{error}</p> : null}
          <button type="submit">连接并验证</button>
        </form>
      </div>
    );
  }

  const activeAgent = agents.find((agent) => agent.id === activeAgentId);
  const activeSession =
    currentSession?.id === activeSessionId
      ? currentSession
      : sessions.find((session) => session.id === activeSessionId);
  const isSubagentSession = Boolean(activeSession?.parent_session_id);
  const parentSessionId = activeSession?.parent_session_id ?? null;
  const editAgentTarget = agents.find((agent) => agent.id === editAgentId);
  const deleteAgentTarget = agents.find((agent) => agent.id === deleteAgentId);
  const exportAgentTarget = agents.find((agent) => agent.id === exportAgentId);
  const renameTarget = sessions.find((session) => session.id === renameSessionId);
  const deleteTarget = sessions.find((session) => session.id === deleteSessionId);
  const sessionsDisabled = !activeAgentId;
  const activeTimelinePreset = timelinePreset(timelinePresetId);
  const timelineItems = [
    ...messages.map((message, index) => ({
      kind: "message" as const,
      at: message.created_at,
      order: index * 2,
      message,
    })),
    ...toolCalls.map((call, index) => ({
      kind: "tool" as const,
      at: call.started_at ?? call.finished_at ?? "",
      order: index * 2 + 1,
      call,
    })),
    ...events.filter(isScheduleEvent).map((event, index) => ({
      kind: "event" as const,
      at: event.ts,
      order: index * 2 + 1,
      event,
    })),
  ]
    .filter((item) => {
      if (item.kind === "event") {
        return activeTimelinePreset.categories.notices.visible;
      }
      if (item.kind === "message") {
        return timelineMessageVisible(item.message.role, timelinePresetId);
      }
      const category = timelineCategoryForTool(item.call.tool_name);
      return activeTimelinePreset.categories[category].visible;
    })
    .sort((left, right) => {
      const leftTime = Date.parse(left.at) || 0;
      const rightTime = Date.parse(right.at) || 0;
      if (leftTime !== rightTime) {
        return leftTime - rightTime;
      }
      return left.order - right.order;
    });
  const displayTimelineItems =
    timelinePresetId === "compact" ? groupCompactTimelineItems(timelineItems) : timelineItems;

  const activityLabel =
    interactions.length > 0 || activeSession?.status === "waiting_input"
      ? "等待输入"
      : runActivity?.label ??
        (sending || activeSession?.status === "running" ? "工作中" : null);
  const activityDetail =
    runActivity?.tool && activityLabel && !activityLabel.includes(runActivity.tool)
      ? runActivity.tool
      : null;
  const activityPhase =
    interactions.length > 0 || activeSession?.status === "waiting_input"
      ? "waiting_input"
      : runActivity?.phase ?? (sending || activeSession?.status === "running" ? "working" : "idle");
  const runBusy = sending || activeSession?.status === "running";
  const revertActionsDisabled =
    runBusy || interactions.length > 0 || revert?.staged === true;

  return (
    <div
      className="studio-layout"
      style={{
        gridTemplateColumns: `${sidebarCollapsed ? SIDEBAR_COLLAPSED_WIDTH : sidebarWidth}px minmax(0, 1fr)`,
      }}
    >
      <aside className={sidebarCollapsed ? "sidebar sidebar-collapsed" : "sidebar"}>
        <div className="brand">
          <div className="brand-heading">
            <h1>freestudio</h1>
            <a
              className="github-link"
              href="https://github.com/yangjiacheng1996/freestudio"
              target="_blank"
              rel="noopener noreferrer"
              aria-label="打开 freestudio GitHub 开源仓库"
              title="GitHub · freestudio（MIT）"
            >
              <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
                <path
                  fill="currentColor"
                  d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"
                />
              </svg>
            </a>
          </div>
          <small>{status}</small>
        </div>

        <nav className="sidebar-nav">
          <button
            type="button"
            className={activeView === "agents" ? "nav-button active" : "nav-button"}
            onClick={() => setActiveView("agents")}
          >
            智能体
          </button>
          <button
            type="button"
            className={activeView === "settings" ? "nav-button active" : "nav-button"}
            onClick={() => {
              setActiveView("settings");
              if (settingsTab === "models") {
                void loadProviders();
              }
            }}
          >
            设置
          </button>
          <button
            type="button"
            className="nav-button"
            title="自动启动当前会话 Chromium"
            onClick={() => void ensureBrowser()}
          >
            浏览器
          </button>
          <button
            type="button"
            className={activeView === "schedules" ? "nav-button active" : "nav-button"}
            onClick={() => setActiveView("schedules")}
          >
            定时任务
          </button>
        </nav>
        <div className="primary-nav-divider" aria-hidden="true" />

        {activeView === "settings" && settingsTab === "storage" ? (
          <div className="storage-submenu" aria-label="存储安全子菜单">
            {([
              ["directory", "存储目录更改"],
              ["cleanup", "清理与日志安全"],
              ["credentials", "凭据安全"],
              ["sync", "同步与远端备份"],
            ] as const).map(([section, label]) => (
              <button
                key={section}
                type="button"
                className={storageSection === section ? "nav-button active" : "nav-button"}
                onClick={() => setStorageSection(section)}
              >
                {label}
              </button>
            ))}
          </div>
        ) : null}

        {activeView === "settings" && settingsTab === "models" ? (
          <section className="sidebar-section">
            <h2>供应商</h2>
            <div className="provider-sidebar-list">
              {providers.map((provider) => (
                <button
                  key={provider.id}
                  type="button"
                  className={
                    provider.id === selectedProviderId ? "list-item active" : "list-item"
                  }
                  onClick={() => void selectProvider(provider.id)}
                >
                  <ProviderLogo
                    name={provider.name}
                    baseUrl={provider.base_url}
                    size={24}
                  />
                  <span className="provider-name">{provider.name}</span>
                  <small className="provider-location">
                    {provider.is_local ? "本地" : "远程"}
                  </small>
                </button>
              ))}
              {providers.length === 0 ? <p className="hint">暂无供应商</p> : null}
            </div>
            <button type="button" onClick={() => void selectProvider(null)}>
              添加供应商
            </button>
          </section>
        ) : null}

        {activeView === "agents" ? (
          <>
            <section className="sidebar-section">
              <h2>智能体管理</h2>
              <div className="agent-list">
                {agents.map((agent) => (
                  <div key={agent.id} className="agent-row">
                    <button
                      type="button"
                      className={agent.id === activeAgentId ? "list-item active" : "list-item"}
                      onClick={() => void selectAgent(agent.id)}
                    >
                      <span>{agent.name}</span>
                      <small>{agent.template_id}</small>
                    </button>
                    <div className="agent-actions">
                      <button
                        type="button"
                        className="icon-button"
                        title="导出 Agent"
                        onClick={() => setExportAgentId(agent.id)}
                      >
                        导出
                      </button>
                      <button
                        type="button"
                        className="icon-button"
                        title="编辑 Agent"
                        onClick={() => {
                          setEditAgentInitialTab("basic");
                          setEditAgentInitialExtensionSection("skills");
                          setEditAgentId(agent.id);
                        }}
                      >
                        编辑
                      </button>
                      <button
                        type="button"
                        className="icon-button danger"
                        title="删除 Agent"
                        onClick={() => setDeleteAgentId(agent.id)}
                      >
                        删除
                      </button>
                    </div>
                  </div>
                ))}
                {agents.length === 0 ? <p className="hint">暂无 Agent，请先创建。</p> : null}
              </div>
              <div className="modal-actions">
                <button type="button" onClick={() => setShowCreateAgent(true)}>
                  创建 Agent
                </button>
                <button type="button" className="secondary" onClick={() => setShowImportAgent(true)}>
                  导入 Agent
                </button>
              </div>
            </section>

            {activeView === "agents" ? (
            <section className={sessionsDisabled ? "sidebar-section disabled" : "sidebar-section"}>
              <h2>会话管理</h2>
              <div className="session-list">
                {sessions.map((session) => (
                  <div key={session.id} className="session-row">
                    <button
                      type="button"
                      disabled={sessionsDisabled}
                      className={session.id === activeSessionId ? "list-item active" : "list-item"}
                      onClick={() => void selectSession(session.id)}
                    >
                      <span>{displaySessionTitle(session.title)}</span>
                      <span
                        className="session-status"
                        title={sessionStatusLabel(session.status)}
                        aria-label={`状态：${sessionStatusLabel(session.status)}`}
                      >
                        <span
                          className={`session-status-dot session-status-${session.status}`}
                          aria-hidden="true"
                        />
                      </span>
                    </button>
                    <div className="session-actions">
                      <button
                        type="button"
                        className="icon-button"
                        disabled={sessionsDisabled}
                        title="重命名会话"
                        onClick={() => setRenameSessionId(session.id)}
                      >
                        重命名
                      </button>
                      <button
                        type="button"
                        className="icon-button danger"
                        disabled={sessionsDisabled}
                        title="删除会话"
                        onClick={() => setDeleteSessionId(session.id)}
                      >
                        删除
                      </button>
                    </div>
                  </div>
                ))}
              </div>
              <button
                type="button"
                className="secondary"
                disabled={sessionsDisabled}
                onClick={() => void createSession()}
              >
                新建会话
              </button>
              {sessionsDisabled ? <p className="hint">请先选择或创建 Agent</p> : null}
            </section>
            ) : null}
          </>
        ) : null}

        <div
          className="sidebar-resizer"
          role="separator"
          aria-orientation="vertical"
          aria-label="调整左侧栏宽度"
          aria-valuemin={SIDEBAR_MIN_WIDTH}
          aria-valuemax={SIDEBAR_MAX_WIDTH}
          aria-valuenow={sidebarWidth}
          tabIndex={0}
          title="拖动调整左侧栏宽度"
          onPointerDown={startSidebarResize}
          onKeyDown={handleSidebarResizeKey}
          onDoubleClick={() => setSidebarWidth(SIDEBAR_DEFAULT_WIDTH)}
        />
        <button
          type="button"
          className="sidebar-collapse-toggle sidebar-collapse-bottom"
          aria-label={sidebarCollapsed ? "展开菜单" : "收起菜单"}
          aria-expanded={!sidebarCollapsed}
          title={sidebarCollapsed ? "展开菜单" : "收起菜单"}
          onClick={() => setSidebarCollapsed((current) => !current)}
        >
          {sidebarCollapsed ? "☰" : "◀ 收起菜单"}
        </button>
      </aside>

      {activeView === "schedules" ? (
        <main className="settings-main">
          <SchedulesPanel
            client={client}
            agents={agents}
            activeAgentId={activeAgentId}
            activeSessionId={activeSessionId}
          />
        </main>
      ) : activeView === "settings" ? (
        <main className="settings-main">
          <div className="settings-hub" role="tablist" aria-label="设置分类">
            {(
              [
                ["models", "模型管理"],
                ["web", "联网与指令"],
                ["storage", "存储安全"],
              ] as Array<[typeof settingsTab, string]>
            ).map(([value, label]) => (
              <button
                key={value}
                type="button"
                role="tab"
                aria-selected={settingsTab === value}
                className={
                  settingsTab === value
                    ? "settings-hub-tab active"
                    : "settings-hub-tab"
                }
                onClick={() => {
                  setSettingsTab(value);
                  if (value === "models") {
                    void loadProviders();
                  }
                }}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="settings-hub-content">
            {settingsTab === "models" ? <SettingsPage client={client} /> : null}
            {settingsTab === "web" ? <WebSettingsPage client={client} /> : null}
            {settingsTab === "storage" ? (
              <>
                {storageSection === "directory" ? (
                  <StorageSettings client={client} onMigrated={handleStorageMigrated} />
                ) : null}
                {storageSection === "cleanup" ? <CleanupSettings client={client} /> : null}
                {storageSection === "credentials" ? <CredentialSettings client={client} /> : null}
                {storageSection === "sync" ? <SyncSettings client={client} /> : null}
              </>
            ) : null}
          </div>
        </main>
      ) : (
        <main className="chat-panel">
          <header className="chat-header">
            <div className="chat-header-title">
              <div className="chat-header-title-line">
                {isSubagentSession && parentSessionId ? (
                  <button
                    type="button"
                    className="subagent-back-button"
                    onClick={() => void selectSession(parentSessionId)}
                    title="返回主会话"
                  >
                    ← 返回主会话
                  </button>
                ) : null}
                <strong>{activeAgent?.name ?? "未选择 Agent"}</strong>
                {isSubagentSession ? (
                  <span className="subagent-session-badge">
                    子会话 · {activeSession?.subagent_type ?? "subagent"}
                  </span>
                ) : null}
                <span>
                  {" "}
                  /{" "}
                  {activeSession
                    ? displaySessionTitle(activeSession.title)
                    : "未选择会话"}
                </span>
              </div>
              {sessionModel ? (
                <div className="session-model-row">
                  <span
                    className={`model-source-badge ${
                      sessionModel.is_local ? "model-source-local" : "model-source-remote"
                    }`}
                  >
                    {sessionModel.is_local ? "本地模型" : "远程模型"}
                  </span>
                  <select
                    className="session-model-select"
                    aria-label="当前会话模型"
                    value={sessionModel.model_pk ?? ""}
                    disabled={
                      runBusy ||
                      interactions.length > 0 ||
                      isSubagentSession ||
                      sessionModel.options.length === 0
                    }
                    onChange={(event) => void setSessionModel(event.target.value || null)}
                  >
                    {sessionModel.model_pk ? null : <option value="">未选择模型</option>}
                    {sessionModel.options.map((option) => (
                      <option key={option.id} value={option.id}>
                        {option.display_name} · {option.provider_name}（
                        {option.is_local ? "本地" : "远程"}）
                      </option>
                    ))}
                  </select>
                  {sessionModel.provider_name ? (
                    <span className="hint">
                      {sessionModel.provider_name}
                      {sessionModel.local_only ? " · 仅允许本地模型" : ""}
                    </span>
                  ) : null}
                </div>
              ) : null}
              {workspace ? (
                <div className="workspace-indicator" title={workspace.path}>
                  <span className="workspace-kind-badge">
                    {workspace.kind === "external" ? "外部工作区" : "默认工作区"}
                  </span>
                  <span className="workspace-path-text">{workspace.path}</span>
                </div>
              ) : null}
            </div>
            <div className="chat-header-status">
              {!isSubagentSession ? (
                <button
                  type="button"
                  className="secondary"
                  disabled={!activeSessionId || runBusy}
                  title="管理 Git 工作树并迁移当前会话工作区"
                  onClick={() => setWorktreeModalOpen(true)}
                >
                  工作树
                </button>
              ) : null}
              <label className="timeline-preset-control">
                <span>时间轴</span>
                <select
                  aria-label="时间轴显示预设"
                  value={timelinePresetId}
                  title={activeTimelinePreset.description}
                  onChange={(event) => {
                    const next = event.target.value as TimelinePreset;
                    setTimelinePresetId(next);
                    saveTimelinePreset(next);
                  }}
                >
                  {TIMELINE_PRESETS.map((preset) => (
                    <option key={preset.id} value={preset.id} title={preset.description}>
                      {preset.label}
                    </option>
                  ))}
                </select>
              </label>
              {activityLabel ? (
                <div
                  className={`agent-activity agent-activity-${activityPhase}`}
                  role="status"
                  aria-live="polite"
                >
                  <span className="activity-spinner" aria-hidden="true" />
                  <span>
                    {activityLabel}
                    {activityDetail ? ` · ${activityDetail}` : ""}
                  </span>
                </div>
              ) : null}
              {error ? <span className="error">{error}</span> : null}
              {contextUsage ? <ContextRingButton usage={contextUsage} /> : null}
            </div>
          </header>

          <section
            className="message-list"
            ref={messageListRef}
            onScroll={(event) => {
              const element = event.currentTarget;
              stickToBottomRef.current =
                element.scrollHeight - element.scrollTop - element.clientHeight < 80;
            }}
          >
            {timelineItems.length === 0 ? <p className="hint">发送一条消息开始对话。</p> : null}
            {displayTimelineItems.map((item) =>
              "calls" in item ? (
                item.calls.length === 1 ? (
                  (() => {
                    const singleCall = item.calls[0]!;
                    return singleCall.tool_name === "subagent" ||
                      singleCall.tool_name === "task" ? (
                      <SubagentToolCallCard
                        key={`tool-${singleCall.id}`}
                        call={singleCall}
                        children={children}
                        onOpen={(sessionId) => void selectSession(sessionId)}
                      />
                    ) : (
                      <ToolCallCard
                        key={`tool-${timelinePresetId}-${singleCall.id}`}
                        call={singleCall}
                        defaultOpen={
                          activeTimelinePreset.categories.tools.defaultOpen ||
                          activeTimelinePreset.categories[
                            timelineCategoryForTool(singleCall.tool_name)
                          ].defaultOpen
                        }
                      />
                    );
                  })()
                ) : (
                  <ToolCallGroup
                    key={item.key}
                    calls={item.calls}
                    children={children}
                    onOpen={(sessionId) => void selectSession(sessionId)}
                  />
                )
              ) : item.kind === "event" ? (
                <div
                  key={`event-${item.event.id}`}
                  className="timeline-notice schedule-notice"
                  role="status"
                >
                  <span className="timeline-notice-badge">定时任务</span>
                  <span>{scheduleEventLabel(item.event)}</span>
                </div>
              ) : item.kind === "message" ? (
                item.message.role === "notice" ? (
                  <div key={`message-${item.message.id}`} className="timeline-notice" role="status">
                    <span className="timeline-notice-badge">
                      {item.message.content.notice_kind === "user_shell" ? "Shell" : "上下文"}
                    </span>
                    <span>{item.message.content.text ?? "上下文已更新"}</span>
                  </div>
                ) : item.message.role === "subagent_result" ? (
                  <SubagentReportCard
                    key={`message-${item.message.id}`}
                    message={item.message}
                    onOpen={(sessionId) => void selectSession(sessionId)}
                  />
                ) : (
                  <div
                    key={`message-${item.message.id}`}
                    className={`message-block ${item.message.role}`}
                  >
                    <article className={`message ${item.message.role}`}>
                      <div className="message-role">
                        {item.message.role}
                        {item.message.content.queued ? (
                          <span className="queued-message-badge">
                            排队中 · {item.message.content.delivery === "steer" ? "插队" : "等待"}
                          </span>
                        ) : null}
                      </div>
                      {item.message.role === "assistant" &&
                      item.message.content.reasoning &&
                      activeTimelinePreset.categories.thinking.visible ? (
                        <details
                          className="reasoning-block"
                          key={`reasoning-${timelinePresetId}-${item.message.id}`}
                          open={activeTimelinePreset.categories.thinking.defaultOpen}
                        >
                          <summary>思考过程</summary>
                          <div className="reasoning-content">
                            {item.message.content.reasoning}
                          </div>
                        </details>
                      ) : null}
                      {item.message.role === "assistant" ? (
                        <div className="message-content markdown-message">
                          <Markdown content={item.message.content.text ?? ""} />
                        </div>
                      ) : (
                        <div className="message-content">
                          {item.message.content.text ?? JSON.stringify(item.message.content)}
                        </div>
                      )}
                      {item.message.content.images && item.message.content.images.length > 0 ? (
                        <div className="message-images">
                          {item.message.content.images.map((image, imageIndex) => (
                            <img
                              key={`${item.message.id}-img-${imageIndex}`}
                              src={image.data_url}
                              alt={image.filename ?? `图片 ${imageIndex + 1}`}
                              title={image.filename ?? undefined}
                            />
                          ))}
                        </div>
                      ) : null}
                    </article>
                    {item.message.role === "assistant" &&
                    (item.message.content.text ?? "").trim() ? (
                      <CopyRawButton
                        text={item.message.content.text ?? ""}
                        tooltip="复制回答"
                        align="left"
                        client={client}
                      />
                    ) : null}
                    {item.message.role === "user" &&
                    ((item.message.content.text ?? "").trim() ||
                      (item.message.content.images?.length ?? 0) > 0) ? (
                      (item.message.content.text ?? "").trim() ? (
                        <CopyRawButton
                          text={item.message.content.text ?? ""}
                          tooltip="复制提示词"
                          align="right"
                          client={client}
                          extraActions={
                            <>
                              <IconActionButton
                                tooltip="编辑并重发"
                                disabled={revertActionsDisabled}
                                onClick={() => void handleEditResend(item.message)}
                              >
                                <EditActionIcon />
                              </IconActionButton>
                              <IconActionButton
                                tooltip="撤销到这里"
                                disabled={revertActionsDisabled}
                                onClick={() => void handleUndoMessage(item.message)}
                              >
                                <UndoActionIcon />
                              </IconActionButton>
                            </>
                          }
                        />
                      ) : (
                        <div className="message-actions message-actions-right">
                          <IconActionButton
                            tooltip="编辑并重发"
                            disabled={revertActionsDisabled}
                            onClick={() => void handleEditResend(item.message)}
                          >
                            <EditActionIcon />
                          </IconActionButton>
                          <IconActionButton
                            tooltip="撤销到这里"
                            disabled={revertActionsDisabled}
                            onClick={() => void handleUndoMessage(item.message)}
                          >
                            <UndoActionIcon />
                          </IconActionButton>
                        </div>
                      )
                    ) : null}
                  </div>
                )
              ) : item.call.tool_name === "subagent" ||
                item.call.tool_name === "task" ? (
                <SubagentToolCallCard
                  key={`tool-${item.call.id}`}
                  call={item.call}
                  children={children}
                  onOpen={(sessionId) => void selectSession(sessionId)}
                />
              ) : (
                <ToolCallCard
                  key={`tool-${timelinePresetId}-${item.call.id}`}
                  call={item.call}
                  defaultOpen={activeTimelinePreset.categories.tools.defaultOpen ||
                    activeTimelinePreset.categories[
                      timelineCategoryForTool(item.call.tool_name)
                    ].defaultOpen}
                />
              ),
            )}
            {streamDraft && (streamDraft.text || streamDraft.reasoning) ? (
              <div className="message-block assistant streaming-message">
                <article className="message assistant">
                  <div className="message-role">ASSISTANT · 流式</div>
                  {streamDraft.reasoning ? (
                    <details className="reasoning-block" open>
                      <summary>思考中</summary>
                      <div className="reasoning-content">{streamDraft.reasoning}</div>
                    </details>
                  ) : null}
                  {streamDraft.text ? (
                    <div className="message-content markdown-message">
                      <Markdown content={streamDraft.text} />
                      <span className="streaming-cursor" aria-hidden="true" />
                    </div>
                  ) : null}
                </article>
              </div>
            ) : null}
          </section>

          <div className="chat-dock">
            {revert?.staged ? (
              <div className="revert-banner" role="status">
                <div className="revert-banner-text">
                  <strong>已暂存撤销</strong>
                  <span className="revert-banner-preview" title={revert.prompt_text ?? ""}>
                    将移除该提示词及其后的对话与工具记录：
                    {revert.prompt_text ?? ""}
                  </span>
                </div>
                <div className="revert-banner-actions">
                  <button
                    type="button"
                    onClick={() => {
                      setPrompt(revert.prompt_text ?? "");
                      setPendingImages([]);
                      textareaRef.current?.focus();
                    }}
                  >
                    编辑重发
                  </button>
                  <button type="button" onClick={() => void handleCommitRevert()}>
                    确认撤销
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => void handleCancelRevert()}
                  >
                    取消
                  </button>
                </div>
              </div>
            ) : null}
            {interactions.map((interaction) => (
              <InteractionForm
                key={interaction.id}
                interaction={interaction}
                disabled={sending || activeSession?.status === "running"}
                onSubmit={(reply) => void replyInteraction(interaction.id, reply)}
                onCancel={(reply) => void replyInteraction(interaction.id, reply)}
              />
            ))}
            {!isSubagentSession &&
            activeTimelinePreset.categories.subagents.visible ? (
              <SubagentActivityBar
                children={children}
                onOpen={(sessionId) => void selectSession(sessionId)}
              />
            ) : null}

            {isSubagentSession ? (
              <div className="subagent-session-bar">
                <div className="subagent-session-info">
                  <span
                    className={`session-status-dot session-status-${activeSession?.status ?? "idle"}`}
                    aria-hidden="true"
                  />
                  <strong>
                    子智能体会话 · {activeSession?.subagent_type ?? "subagent"}
                  </strong>
                  <span className="subagent-session-status">
                    {subagentStatusInfo({
                      status: activeSession?.status ?? "idle",
                      last_run_status: null,
                    }).label}
                    {activeSession?.status === "waiting_input"
                      ? " · 请在上方完成审批或回答"
                      : ""}
                  </span>
                </div>
                <div className="subagent-session-actions">
                  {activeSession?.status === "running" ? (
                    <button
                      type="button"
                      className="secondary"
                      disabled={stopping}
                      onClick={() => void cancelRun()}
                    >
                      {stopping ? "停止中..." : "停止子任务"}
                    </button>
                  ) : null}
                  {parentSessionId ? (
                    <button
                      type="button"
                      onClick={() => void selectSession(parentSessionId)}
                    >
                      返回主会话
                    </button>
                  ) : null}
                </div>
              </div>
            ) : (
            <form
              className="composer"
              onSubmit={(event) => void handleSendPrompt(event)}
              onDragOver={(event) => {
                if (event.dataTransfer.types.includes("Files")) {
                  event.preventDefault();
                }
              }}
              onDrop={(event) => {
                const files = Array.from(event.dataTransfer.files).filter((file) =>
                  file.type.startsWith("image/"),
                );
                if (files.length > 0) {
                  event.preventDefault();
                  void addImageFiles(files);
                }
              }}
            >
              <div className="composer-main">
                {pendingImages.length > 0 ? (
                  <div className="composer-attachments">
                    {pendingImages.map((image) => (
                      <div className="composer-attachment" key={image.id}>
                        <img src={image.data_url} alt={image.filename} title={image.filename} />
                        <button
                          type="button"
                          className="attachment-remove"
                          aria-label={`移除图片 ${image.filename}`}
                          disabled={sending}
                          onClick={() =>
                            setPendingImages((current) =>
                              current.filter((item) => item.id !== image.id),
                            )
                          }
                        >
                          ×
                        </button>
                      </div>
                    ))}
                  </div>
                ) : null}
                <textarea
                  ref={textareaRef}
                  rows={1}
                  aria-label="消息输入框"
                  placeholder={
                    interactions.length > 0
                      ? "请先完成上方的审批或回答..."
                      : runBusy
                        ? delivery === "steer"
                          ? "输入消息将插队到下个模型调用前（Ctrl+Enter 也可发送）..."
                          : "输入消息将在当前任务完成后排队发送..."
                        : "输入消息，/ 命令，@ 引用工作区文件（支持 #L10-L20），! 执行 Shell，或粘贴/拖入图片..."
                  }
                  value={prompt}
                  onChange={(event) => setPrompt(event.target.value)}
                  onKeyDown={handleComposerKeyDown}
                  onPaste={handleComposerPaste}
                  disabled={!activeSessionId || interactions.length > 0}
                />
                {imageError ? <p className="error">{imageError}</p> : null}
                {showAtMenu ? (
                  <div className="slash-menu at-file-menu" role="listbox" aria-label="工作区文件引用">
                    <div className="composer-menu-title">工作区文件引用（@）</div>
                    {atMatches.length === 0 ? (
                      <p className="hint composer-menu-empty">没有匹配的工作区文件</p>
                    ) : null}
                    {atMatches.map((file, fileIndex) => (
                      <button
                        key={file.path}
                        type="button"
                        role="option"
                        aria-selected={fileIndex === boundedAtIndex}
                        className={
                          fileIndex === boundedAtIndex
                            ? "slash-command-row selected"
                            : "slash-command-row"
                        }
                        onMouseEnter={() => setAtIndex(fileIndex)}
                        onClick={() => selectAtReference(file.path)}
                      >
                        <span className="slash-command-name">@{file.path}</span>
                        <span className="slash-command-desc">{file.name}</span>
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>
              {showSlashMenu ? (
                <div className="slash-menu" role="listbox" aria-label="斜杠命令">
                  <div className="composer-menu-title">斜杠命令</div>
                  {slashMatches.map((command) => {
                    const enabledIndex = enabledSlashMatches.findIndex(
                      (item) => item.name === command.name,
                    );
                    const selected = !command.disabled && enabledIndex === boundedSlashIndex;
                    return (
                      <button
                        key={command.name}
                        type="button"
                        role="option"
                        aria-selected={selected}
                        className={selected ? "slash-command-row selected" : "slash-command-row"}
                        disabled={command.disabled}
                        onMouseEnter={() => {
                          if (!command.disabled && enabledIndex >= 0) {
                            setSlashIndex(enabledIndex);
                          }
                        }}
                        onClick={() => {
                          if (command.disabled) {
                            return;
                          }
                          fillSlashCommand(command.name);
                        }}
                      >
                        <span className="slash-command-name">/{command.name}</span>
                        <span className="slash-command-desc">{command.description}</span>
                        {command.hint ? (
                          <span className="composer-menu-badge">{command.hint}</span>
                        ) : null}
                      </button>
                    );
                  })}
                </div>
              ) : null}
              <input
                ref={fileInputRef}
                type="file"
                accept="image/png,image/jpeg,image/webp,image/gif"
                multiple
                className="file-input-hidden"
                aria-label="选择图片"
                onChange={handleImageInputChange}
              />
              <div className="composer-toolbar">
                <div className="plus-menu-wrapper" ref={plusMenuRef}>
                  <button
                    type="button"
                    className="plus-button"
                    aria-label="更多操作"
                    aria-haspopup="menu"
                    aria-expanded={plusMenuOpen}
                    disabled={!activeSessionId || interactions.length > 0}
                    onClick={() => setPlusMenuOpen((open) => !open)}
                  >
                    ＋
                  </button>
                  {plusMenuOpen ? (
                    <div className="composer-menu plus-menu" role="menu">
                      <button
                        type="button"
                        role="menuitem"
                        className="composer-menu-item"
                        disabled={
                          !activeSessionId ||
                          interactions.length > 0 ||
                          pendingImages.length >= MAX_ATTACHED_IMAGES
                        }
                        title={`最多 ${MAX_ATTACHED_IMAGES} 张图片，单张不超过 5MB`}
                        onClick={() => {
                          setPlusMenuOpen(false);
                          fileInputRef.current?.click();
                        }}
                      >
                        <span>添加图片</span>
                        <kbd>Ctrl U</kbd>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        className="composer-menu-item"
                        disabled={!activeSessionId || interactions.length > 0}
                        onClick={() => {
                          setPlusMenuOpen(false);
                          setSlashIndex(0);
                          setPrompt("/");
                          textareaRef.current?.focus();
                        }}
                      >
                        <span>命令</span>
                        <kbd>/</kbd>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        className="composer-menu-item"
                        disabled={!activeSessionId || interactions.length > 0}
                        onClick={() => {
                          setPlusMenuOpen(false);
                          insertAtReference();
                        }}
                      >
                        <span>引用工作区文件</span>
                        <kbd>@</kbd>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        className="composer-menu-item"
                        disabled={!activeSessionId || interactions.length > 0}
                        onClick={() => {
                          setPlusMenuOpen(false);
                          insertShellShortcut();
                        }}
                      >
                        <span>Shell 快捷命令</span>
                        <kbd>!</kbd>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        className="composer-menu-item"
                        onClick={() => {
                          setPlusMenuOpen(false);
                          setCommandPaletteOpen(true);
                        }}
                      >
                        <span>命令面板</span>
                        <kbd>Ctrl K</kbd>
                      </button>
                    </div>
                  ) : null}
                </div>
                <div className="composer-toolbar-spacer" />
                {runBusy ? (
                  <>
                    <select
                      className="delivery-select"
                      aria-label="运行中消息发送方式"
                      value={delivery}
                      onChange={(event) =>
                        setDelivery(event.target.value === "steer" ? "steer" : "queue")
                      }
                    >
                      <option value="queue">排队等待</option>
                      <option value="steer">插队到下一步</option>
                    </select>
                    <button
                      type="button"
                      className="secondary"
                      disabled={stopping}
                      onClick={() => void cancelRun()}
                    >
                      {stopping ? "停止中..." : "停止"}
                    </button>
                  </>
                ) : null}
                <button
                  type="submit"
                  className="send-button"
                  disabled={
                    !activeSessionId ||
                    interactions.length > 0 ||
                    (!prompt.trim() && pendingImages.length === 0)
                  }
                >
                  {runBusy ? (delivery === "steer" ? "插队发送" : "排队发送") : "发送"}
                </button>
              </div>
            </form>
            )}
          </div>
        </main>
      )}

      {toolValidationAlert ? (
        <Modal title="自定义工具异常" onClose={clearToolValidationAlert}>
          <div className="tool-validation-dialog">
            <p>
              Agent 的自定义工具目录（tools/）检查未通过，已阻止启动。请修复异常工具后再试。
            </p>
            <p className="error">{toolValidationAlert.message}</p>
            {toolValidationAlert.details ? (
              <pre className="tool-validation-details">{toolValidationAlert.details}</pre>
            ) : null}
            <div className="modal-actions">
              <button
                type="button"
                onClick={() => {
                  const targetAgentId = toolValidationAlert.agentId ?? activeAgentId;
                  clearToolValidationAlert();
                  if (targetAgentId) {
                    setEditAgentInitialTab("extensions");
                    setEditAgentInitialExtensionSection("custom");
                    setEditAgentId(targetAgentId);
                  }
                }}
              >
                确定，前往处理
              </button>
            </div>
          </div>
        </Modal>
      ) : null}

      {remoteConfirm ? (
        <Modal title="确认发送到远程模型" onClose={handleCancelRemoteConfirm}>
          <div className="remote-confirm">
            <p>{remoteConfirm.message}</p>
            <p className="hint">
              确认后将按当前 Agent 与供应商记住该选择，后续消息不会重复询问；可在编辑 Agent
              时启用“仅允许本地模型”随时禁止外发。
            </p>
            {remoteConfirm.content ? (
              <pre className="remote-confirm-preview">{remoteConfirm.content}</pre>
            ) : null}
            {remoteConfirm.images.length > 0 ? (
              <p className="hint">将同时发送 {remoteConfirm.images.length} 张图片。</p>
            ) : null}
            <div className="modal-actions">
              <button type="button" onClick={() => void confirmRemoteSend()}>
                确认并发送
              </button>
              <button
                type="button"
                className="secondary"
                onClick={handleCancelRemoteConfirm}
              >
                取消
              </button>
            </div>
          </div>
        </Modal>
      ) : null}

      {showCreateAgent ? (
        <CreateAgentModal
          client={client}
          templates={templates}
          onCancel={() => setShowCreateAgent(false)}
          onSubmit={(name, templateId, modelPks, defaultModelPk, workspacePath, options) => {
            setShowCreateAgent(false);
            void createAgent(
              name,
              templateId,
              modelPks,
              defaultModelPk,
              workspacePath,
              options,
            );
          }}
        />
      ) : null}

      {showImportAgent ? (
        <Modal title="导入 Agent" onClose={() => setShowImportAgent(false)}>
          <AgentIOSection
            client={client}
            mode="import"
            onImported={async () => {
              await refreshAgents();
              setShowImportAgent(false);
            }}
            onConflict={(conflictAgent) => {
              setEditAgentId(conflictAgent.id);
              setShowImportAgent(false);
            }}
          />
        </Modal>
      ) : null}

      {exportAgentTarget ? (
        <Modal title="导出 Agent" onClose={() => setExportAgentId(null)}>
          <AgentIOSection client={client} agent={exportAgentTarget} mode="export" />
        </Modal>
      ) : null}

      {editAgentTarget ? (
        <EditAgentModal
          key={`${editAgentTarget.id}-${editAgentInitialTab}-${editAgentInitialExtensionSection}`}
          client={client}
          agent={editAgentTarget}
          initialTab={editAgentInitialTab}
          initialExtensionSection={editAgentInitialExtensionSection}
          onCancel={() => setEditAgentId(null)}
          onSaved={async () => {
            await refreshAgents();
            await refreshWorkspace();
            setEditAgentId(null);
          }}
        />
      ) : null}

      {deleteAgentTarget ? (
        <DeleteAgentModal
          agentName={deleteAgentTarget.name}
          busy={deletingAgent}
          onCancel={() => setDeleteAgentId(null)}
          onConfirm={() => {
            const agentId = deleteAgentTarget.id;
            setDeletingAgent(true);
            void deleteAgent(agentId).finally(() => {
              setDeletingAgent(false);
              setDeleteAgentId(null);
            });
          }}
        />
      ) : null}

      {renameTarget ? (
        <RenameSessionModal
          initialTitle={renameTarget.title}
          onCancel={() => setRenameSessionId(null)}
          onSubmit={(title) => {
            setRenameSessionId(null);
            void renameSession(renameTarget.id, title);
          }}
        />
      ) : null}

      {deleteTarget ? (
        <Modal title="删除会话" onClose={() => setDeleteSessionId(null)}>
          <p className="modal-message">
            确认删除会话“{displaySessionTitle(deleteTarget.title)}”吗？该操作不可恢复。
          </p>
          <div className="modal-actions">
            <button
              type="button"
              className="danger"
              onClick={() => {
                setDeleteSessionId(null);
                void deleteSession(deleteTarget.id);
              }}
            >
              删除
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => setDeleteSessionId(null)}
            >
              取消
            </button>
          </div>
        </Modal>
      ) : null}

      {commandPaletteOpen ? (
        <CommandPalette
          items={[
            {
              id: "new",
              label: "新建会话",
              description: "创建一个空白会话",
              run: () => void createSession(),
            },
            {
              id: "stop",
              label: "停止当前运行",
              description: "取消当前会话运行中的任务",
              run: () => void cancelRun(),
            },
            {
              id: "compact",
              label: "压缩上下文",
              description: "手动压缩当前会话上下文",
              run: () => void compactContext(),
            },
            {
              id: "undo",
              label: "撤销文件步骤（/undo）",
              description: "恢复上一个模型步骤快照",
              keywords: "snapshot revert",
              run: () => void undoSnapshot(),
            },
            {
              id: "redo",
              label: "重做文件步骤（/redo）",
              description: "恢复被撤销的文件步骤快照",
              keywords: "snapshot",
              run: () => void redoSnapshot(),
            },
            {
              id: "btw",
              label: "侧问（/btw）",
              description: "临时提问，不写入会话历史",
              keywords: "side question",
              run: () => {
                setPrompt("/btw ");
                textareaRef.current?.focus();
              },
            },
            {
              id: "file-ref",
              label: "引用工作区文件（@）",
              description: "在输入框中插入 @ 文件引用",
              run: insertAtReference,
            },
            {
              id: "shell",
              label: "Shell 快捷命令（!）",
              description: "直接在工作区执行 Shell 命令",
              run: insertShellShortcut,
            },
            {
              id: "worktree",
              label: "Git 工作树与会话迁移",
              description: "创建/查看工作树并迁移当前会话工作区",
              run: () => setWorktreeModalOpen(true),
            },
            {
              id: "web",
              label: "联网设置与全局指令",
              description: "配置 web_fetch / web_search 与全局 AGENTS.md",
              run: () => {
                setActiveView("settings");
                setSettingsTab("web");
              },
            },
            ...workspaceCommands.map((command) => ({
              id: `workspace-command:${command.name}`,
              label: `/${command.name}`,
              description: command.description,
              keywords: `command 工作区 ${command.path}`,
              run: () => {
                setPrompt(`/${command.name} `);
                textareaRef.current?.focus();
              },
            })),
            {
              id: "help",
              label: "查看斜杠命令帮助",
              description: "列出全部可用斜杠命令",
              run: () => void executeSlashCommand("help"),
            },
          ] satisfies CommandPaletteItem[]}
          onClose={() => setCommandPaletteOpen(false)}
        />
      ) : null}
      {worktreeModalOpen && activeAgentId && activeSessionId ? (
        <WorktreeModal
          client={client}
          agentId={activeAgentId}
          sessionId={activeSessionId}
          onClose={() => setWorktreeModalOpen(false)}
        />
      ) : null}
      {sideAnswer ? (
        <Modal title="侧问（不写入历史）" onClose={() => setSideAnswer(null)}>
          <div className="side-answer">
            <p className="hint">问题：{sideAnswer.question}</p>
            <div className="message-content markdown-message">
              <Markdown content={sideAnswer.answer} />
            </div>
            <div className="modal-actions">
              <button type="button" onClick={() => setSideAnswer(null)}>
                关闭
              </button>
            </div>
          </div>
        </Modal>
      ) : null}
      {alertMessage ? <AlertModal message={alertMessage} onClose={clearAlert} /> : null}
    </div>
  );
}
