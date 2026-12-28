import type {
  InteractionApiModel,
  InteractionQuestion,
  InteractionReply,
} from "@freestudio/core";
import { useState, type FormEvent, type ReactElement } from "react";

interface InteractionFormProps {
  interaction: InteractionApiModel;
  disabled: boolean;
  onSubmit: (reply: InteractionReply) => void;
  onCancel: (reply: InteractionReply) => void;
}

function initialAnswers(questions: InteractionQuestion[]): Record<string, unknown> {
  const answers: Record<string, unknown> = {};
  for (const question of questions) {
    if (question.default !== undefined && question.default !== null) {
      answers[question.id] = question.default;
    } else if (question.type === "multi_select") {
      answers[question.id] = [];
    } else if (question.type === "boolean") {
      answers[question.id] = false;
    } else {
      answers[question.id] = "";
    }
  }
  return answers;
}

function effectiveAnswer(
  question: InteractionQuestion,
  answers: Record<string, unknown>,
  customValues: Record<string, string>,
): unknown {
  const value = answers[question.id];
  const custom = (customValues[question.id] ?? "").trim();
  if (question.type === "single_select") {
    if (custom) {
      return custom;
    }
    return typeof value === "string" ? value : "";
  }
  if (question.type === "multi_select") {
    const selected = Array.isArray(value) ? value.filter((item) => typeof item === "string") : [];
    if (custom && !selected.includes(custom)) {
      return [...selected, custom];
    }
    return selected;
  }
  return value;
}

function isRequiredValid(question: InteractionQuestion, value: unknown): boolean {
  if (question.required === false) {
    return true;
  }
  if (question.type === "boolean") {
    return typeof value === "boolean";
  }
  if (question.type === "multi_select") {
    return Array.isArray(value) && value.length > 0;
  }
  return typeof value === "string" && value.trim().length > 0;
}

function displayInteractionTitle(request: InteractionApiModel["request"]): string {
  if (request.kind === "question" && request.title === "Agent question") {
    return "需要你的回答";
  }
  if (request.kind === "tool_approval") {
    const toolName = request.metadata?.tool_name;
    if (typeof toolName === "string" && toolName) {
      return `工具调用审批：${toolName}`;
    }
  }
  return request.title;
}

function displayInteractionDescription(request: InteractionApiModel["request"]): string {
  if (
    request.kind === "question" &&
    request.description === "The agent needs your input to continue."
  ) {
    return "点击选项直接作为回答，或在下方输入自定义答案后提交。";
  }
  return request.description ?? "";
}

function displayOptionLabel(
  request: InteractionApiModel["request"],
  value: string,
  fallback: string,
): string {
  if (request.kind !== "tool_approval") {
    return fallback;
  }
  if (value === "approve") {
    return "允许一次";
  }
  if (value === "always") {
    return "始终允许（仅保存本次 action + resource 的窄规则）";
  }
  if (value === "reject") {
    return "拒绝";
  }
  return fallback;
}

function metadataText(metadata: Record<string, unknown> | undefined, key: string): string {
  const value = metadata?.[key];
  if (Array.isArray(value)) {
    return value.map((item) => String(item)).join(", ");
  }
  if (typeof value === "boolean") {
    return value ? "是" : "否";
  }
  return typeof value === "string" ? value : "";
}

function collectAnswers(
  questions: InteractionQuestion[],
  answers: Record<string, unknown>,
  customValues: Record<string, string>,
): { answers: Record<string, unknown>; missingLabel: string | null } {
  const finalAnswers: Record<string, unknown> = {};
  for (const question of questions) {
    const value = effectiveAnswer(question, answers, customValues);
    if (!isRequiredValid(question, value)) {
      return { answers: finalAnswers, missingLabel: question.label };
    }
    if (Array.isArray(value)) {
      if (value.length > 0) {
        finalAnswers[question.id] = value;
      }
    } else if (value !== "" && value !== undefined) {
      finalAnswers[question.id] = value;
    }
  }
  return { answers: finalAnswers, missingLabel: null };
}

export function InteractionForm({
  interaction,
  disabled,
  onSubmit,
  onCancel,
}: InteractionFormProps): ReactElement {
  const request = interaction.request;
  const isQuestion = request.kind === "question";
  const metadata = request.metadata;
  const approvalAction = metadataText(metadata, "action");
  const approvalResources = metadataText(metadata, "resources");
  const approvalReason = metadataText(metadata, "reason");
  const originTitle =
    interaction.origin_subagent_title ?? metadataText(metadata, "origin_subagent_title");
  const originType =
    interaction.origin_subagent_type ?? metadataText(metadata, "origin_subagent_type");
  const [answers, setAnswers] = useState<Record<string, unknown>>(() =>
    initialAnswers(request.questions),
  );
  const [customValues, setCustomValues] = useState<Record<string, string>>({});
  const [validationError, setValidationError] = useState<string | null>(null);

  function setAnswer(questionId: string, value: unknown): void {
    setAnswers((current) => ({ ...current, [questionId]: value }));
  }

  function setCustomValue(questionId: string, value: string): void {
    setCustomValues((current) => ({ ...current, [questionId]: value }));
  }

  function handleOptionClick(question: InteractionQuestion, optionValue: string): void {
    const current = answers[question.id];
    if (question.type === "single_select") {
      const nextAnswers = { ...answers, [question.id]: optionValue };
      const nextCustomValues = { ...customValues, [question.id]: "" };
      setAnswers(nextAnswers);
      setCustomValues(nextCustomValues);
      setValidationError(null);
      if (!isQuestion) {
        return;
      }
      const collected = collectAnswers(request.questions, nextAnswers, nextCustomValues);
      if (!collected.missingLabel) {
        onSubmit({
          version: request.version ?? 1,
          id: interaction.id,
          cancelled: false,
          answers: collected.answers,
        });
      }
      return;
    }
    if (question.type === "multi_select") {
      const selected = Array.isArray(current) ? current.filter((item) => typeof item === "string") : [];
      const next = selected.includes(optionValue)
        ? selected.filter((item) => item !== optionValue)
        : [...selected, optionValue];
      setAnswer(question.id, next);
    }
  }

  function handleCustomChange(question: InteractionQuestion, value: string): void {
    setCustomValue(question.id, value);
    if (question.type === "single_select" && value.trim()) {
      setAnswer(question.id, "");
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const collected = collectAnswers(request.questions, answers, customValues);
    if (collected.missingLabel) {
      setValidationError(`请回答必填问题：${collected.missingLabel}`);
      return;
    }
    setValidationError(null);
    onSubmit({
      version: request.version ?? 1,
      id: interaction.id,
      cancelled: false,
      answers: collected.answers,
    });
  }

  function handleCancel(): void {
    onCancel({
      version: request.version ?? 1,
      id: interaction.id,
      cancelled: true,
      answers: {},
    });
  }

  return (
    <form
      className={isQuestion ? "interaction-form question-interaction" : "interaction-form"}
      onSubmit={handleSubmit}
    >
      <div className="interaction-heading">
        <strong>{displayInteractionTitle(request)}</strong>
        {request.kind === "tool_approval" ? (
          <span className="badge">工具审批</span>
        ) : (
          <span className="badge">提问</span>
        )}
      </div>
      {originTitle ? (
        <p className="interaction-origin">
          来自子智能体：{originTitle}
          {originType ? `（${originType}）` : ""}。本审批/回答统一在主会话处理。
        </p>
      ) : null}
      {!isQuestion && (approvalAction || approvalResources || approvalReason) ? (
        <div className="interaction-metadata">
          {approvalAction ? (
            <span>
              <strong>动作：</strong>
              {approvalAction}
            </span>
          ) : null}
          {approvalResources ? (
            <span>
              <strong>资源：</strong>
              {approvalResources}
            </span>
          ) : null}
          <span>
            <strong>越界：</strong>
            {metadataText(metadata, "boundary") || "否"}
            {" · "}
            <strong>不可逆：</strong>
            {metadataText(metadata, "irreversible") || "否"}
            {" · "}
            <strong>已知：</strong>
            {metadataText(metadata, "known") || "是"}
          </span>
          {approvalReason ? (
            <span>
              <strong>原因：</strong>
              {approvalReason}
            </span>
          ) : null}
        </div>
      ) : null}
      {displayInteractionDescription(request) ? (
        <p className="interaction-description">{displayInteractionDescription(request)}</p>
      ) : null}
      {request.questions.map((question) => {
        const value = answers[question.id];
        const options = (question.options ?? []).slice(0, 4);
        const showCustomInput = isQuestion && question.type !== "text" && question.type !== "boolean"
          ? true
          : question.allow_custom;
        return (
          <div className="question-block" key={question.id}>
            <div className="question-label">{question.label}</div>

            {question.type === "single_select" || question.type === "multi_select" ? (
              <div className="question-options" role="group" aria-label={question.label}>
                {options.map((option, index) => {
                  const selected =
                    question.type === "single_select"
                      ? value === option.value
                      : Array.isArray(value) && value.includes(option.value);
                  return (
                    <button
                      key={option.value}
                      type="button"
                      className={selected ? "question-option selected" : "question-option"}
                      aria-pressed={selected}
                      disabled={disabled}
                      onClick={() => handleOptionClick(question, option.value)}
                    >
                      <span className="question-option-key">{index + 1}</span>
                      <span className="question-option-content">
                        <strong>
                          {displayOptionLabel(request, option.value, option.label)}
                        </strong>
                        {option.description ? <small>{option.description}</small> : null}
                      </span>
                      {selected ? (
                        <span className="question-option-check" aria-hidden="true">
                          ✓
                        </span>
                      ) : null}
                    </button>
                  );
                })}
              </div>
            ) : null}

            {showCustomInput ? (
              <input
                className="question-custom-input"
                placeholder={
                  question.type === "multi_select"
                    ? "自定义答案（可补充选项）..."
                    : "或输入自定义答案..."
                }
                value={customValues[question.id] ?? ""}
                onChange={(event) => handleCustomChange(question, event.target.value)}
                disabled={disabled}
                aria-label={`${question.label} 自定义答案`}
              />
            ) : null}

            {question.type === "text" ? (
              <textarea
                rows={3}
                placeholder="请输入回答..."
                value={typeof value === "string" ? value : ""}
                onChange={(event) => setAnswer(question.id, event.target.value)}
                disabled={disabled}
                aria-label={question.label}
              />
            ) : null}

            {question.type === "boolean" ? (
              <div className="question-options" role="group" aria-label={question.label}>
                {[
                  { value: true, label: "是" },
                  { value: false, label: "否" },
                ].map((option, index) => {
                  const selected = value === option.value;
                  return (
                    <button
                      key={String(option.value)}
                      type="button"
                      className={selected ? "question-option selected" : "question-option"}
                      aria-pressed={selected}
                      disabled={disabled}
                      onClick={() => setAnswer(question.id, option.value)}
                    >
                      <span className="question-option-key">{index + 1}</span>
                      <span className="question-option-content">
                        <strong>{option.label}</strong>
                      </span>
                      {selected ? (
                        <span className="question-option-check" aria-hidden="true">
                          ✓
                        </span>
                      ) : null}
                    </button>
                  );
                })}
              </div>
            ) : null}

            {Array.isArray(value) && question.type === "multi_select" ? (
              <small className="question-selected-hint">
                已选：{value.length > 0 ? `${value.length} 项` : "未选择"}
              </small>
            ) : null}
          </div>
        );
      })}
      {validationError ? <p className="error">{validationError}</p> : null}
      <div className="interaction-actions">
        <button type="submit" disabled={disabled}>
          {request.kind === "tool_approval" ? "提交审批" : "提交回答"}
        </button>
        <button type="button" className="secondary" onClick={handleCancel} disabled={disabled}>
          取消
        </button>
      </div>
    </form>
  );
}
