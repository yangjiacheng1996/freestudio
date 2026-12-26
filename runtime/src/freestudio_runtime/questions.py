"""OpenCode-style question interaction adapter backed by freechain AskUserQuestionMiddleware."""

from __future__ import annotations

import json
from typing import Any

from freechain.agents.middleware import AskUserQuestionMiddleware
from freechain.agents.middleware.ask_user import AskUserQuestionInput, QuestionSpec
from freechain.agents.middleware.interaction import (
    InteractionValidationError,
    answer_values,
    make_interaction_request,
    request_interaction,
)
from freechain.tools import Tool, ToolException, ToolRuntime

MAX_QUESTION_OPTIONS = 4

QUESTION_TITLE = "需要你的回答"
QUESTION_DESCRIPTION = "请选择一个选项，或在下方输入自定义答案后提交。"
QUESTION_TOOL_DESCRIPTION = (
    "Ask the user one or more structured questions. Use this when requirements are "
    "ambiguous or a decision from the user is needed. Choice questions support at most "
    "4 preset options; the UI also always provides a custom answer input. Answers come "
    "back as JSON keyed by question id."
)


def normalize_question_payload(question: dict[str, Any]) -> dict[str, Any]:
    """Normalize a question spec for the freestudio UI interaction contract."""
    normalized = dict(question)
    question_type = normalized.get("type")
    if question_type in ("single_select", "multi_select"):
        raw_options = normalized.get("options")
        options = list(raw_options) if isinstance(raw_options, list) else []
        normalized["options"] = options[:MAX_QUESTION_OPTIONS]
        normalized["allow_custom"] = True
    return normalized


class FreestudioAskUserQuestionMiddleware(AskUserQuestionMiddleware):
    """AskUserQuestionMiddleware with <=4 option buttons and always-on custom answers."""

    def __init__(self) -> None:
        super().__init__(tool_name="ask_user_question", title=QUESTION_TITLE)

        def ask_user_question(questions: list[QuestionSpec], runtime: ToolRuntime) -> str:
            question_dicts: list[dict[str, Any]] = []
            for question in questions:
                raw = question.model_dump() if hasattr(question, "model_dump") else dict(question)
                question_dicts.append(normalize_question_payload(raw))
            tool_call_id = runtime.tool_call_id or ""
            try:
                request = make_interaction_request(
                    kind="question",
                    questions=question_dicts,
                    title=QUESTION_TITLE,
                    description=QUESTION_DESCRIPTION,
                    metadata={
                        "tool_call_id": tool_call_id,
                        "question_count": len(question_dicts),
                    },
                    interaction_id=f"ask-{tool_call_id}" if tool_call_id else None,
                )
            except InteractionValidationError as exc:
                raise ToolException(f"invalid questions: {exc}") from exc
            response = request_interaction(request)
            if response.get("cancelled"):
                return json.dumps({"cancelled": True}, ensure_ascii=False)
            answers = answer_values(request, response)
            return json.dumps({"answers": answers}, ensure_ascii=False, sort_keys=True)

        self._tool = Tool(
            ask_user_question,
            name="ask_user_question",
            description=QUESTION_TOOL_DESCRIPTION,
            args_schema=AskUserQuestionInput,
        )
        self.tools = (self._tool,)
