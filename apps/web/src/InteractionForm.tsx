import type {
  InteractionApiModel,
  InteractionQuestion,
  InteractionReply,
  QuestionOption,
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

function optionLabel(options: QuestionOption[] | undefined, value: unknown): string {
  const found = options?.find((option) => option.value === value);
  return found?.label ?? String(value);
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

export function InteractionForm({
  interaction,
  disabled,
  onSubmit,
  onCancel,
}: InteractionFormProps): ReactElement {
  const request = interaction.request;
  const [answers, setAnswers] = useState<Record<string, unknown>>(() =>
    initialAnswers(request.questions),
  );
  const [customValues, setCustomValues] = useState<Record<string, string>>({});
  const [validationError, setValidationError] = useState<string | null>(null);

  function setAnswer(questionId: string, value: unknown): void {
    setAnswers((current) => ({ ...current, [questionId]: value }));
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    const finalAnswers: Record<string, unknown> = {};
    for (const question of request.questions) {
      let value = answers[question.id];
      if (question.type === "single_select" && value === "__custom__") {
        value = customValues[question.id] ?? "";
      }
      if (question.type === "multi_select") {
        const selected = Array.isArray(value) ? [...value] : [];
        const custom = (customValues[question.id] ?? "")
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean);
        value = [...selected, ...custom];
      }
      if (!isRequiredValid(question, value)) {
        setValidationError(`请回答必填问题：${question.label}`);
        return;
      }
      if (value !== "" && value !== undefined) {
        finalAnswers[question.id] = value;
      }
    }
    setValidationError(null);
    onSubmit({
      version: request.version ?? 1,
      id: interaction.id,
      cancelled: false,
      answers: finalAnswers,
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
    <form className="interaction-form" onSubmit={handleSubmit}>
      <div className="interaction-heading">
        <strong>{request.title}</strong>
        {request.kind === "tool_approval" ? <span className="badge">工具审批</span> : null}
      </div>
      {request.description ? <p className="interaction-description">{request.description}</p> : null}
      {request.questions.map((question) => {
        const value = answers[question.id];
        return (
          <div className="question-block" key={question.id}>
            <label className="question-label">{question.label}</label>
            {question.type === "single_select" ? (
              <>
                <select
                  value={typeof value === "string" ? value : ""}
                  onChange={(event) => setAnswer(question.id, event.target.value)}
                  disabled={disabled}
                >
                  <option value="">请选择</option>
                  {(question.options ?? []).map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                  {question.allow_custom ? <option value="__custom__">其他（自定义输入）</option> : null}
                </select>
                {value === "__custom__" ? (
                  <input
                    placeholder="请输入自定义答案"
                    value={customValues[question.id] ?? ""}
                    onChange={(event) =>
                      setCustomValues((current) => ({
                        ...current,
                        [question.id]: event.target.value,
                      }))
                    }
                    disabled={disabled}
                  />
                ) : null}
              </>
            ) : null}
            {question.type === "multi_select" ? (
              <>
                <div className="options-list">
                  {(question.options ?? []).map((option) => {
                    const selected = Array.isArray(value) ? value : [];
                    const checked = selected.includes(option.value);
                    return (
                      <label className="checkbox-option" key={option.value}>
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={disabled}
                          onChange={(event) => {
                            const next = event.target.checked
                              ? [...selected, option.value]
                              : selected.filter((item) => item !== option.value);
                            setAnswer(question.id, next);
                          }}
                        />
                        <span>{option.label}</span>
                      </label>
                    );
                  })}
                </div>
                {question.allow_custom ? (
                  <input
                    placeholder="自定义值（多个用英文逗号分隔）"
                    value={customValues[question.id] ?? ""}
                    onChange={(event) =>
                      setCustomValues((current) => ({
                        ...current,
                        [question.id]: event.target.value,
                      }))
                    }
                    disabled={disabled}
                  />
                ) : null}
              </>
            ) : null}
            {question.type === "text" ? (
              <textarea
                rows={3}
                value={typeof value === "string" ? value : ""}
                onChange={(event) => setAnswer(question.id, event.target.value)}
                disabled={disabled}
              />
            ) : null}
            {question.type === "boolean" ? (
              <label className="checkbox-option">
                <input
                  type="checkbox"
                  checked={value === true}
                  disabled={disabled}
                  onChange={(event) => setAnswer(question.id, event.target.checked)}
                />
                <span>是</span>
              </label>
            ) : null}
            {Array.isArray(value) && question.type === "multi_select" ? (
              <small>已选：{value.map((item) => optionLabel(question.options, item)).join("、")}</small>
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
