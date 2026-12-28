from __future__ import annotations

import freechain
from freechain.agents.middleware import (
    INTERACTION_PROTOCOL_VERSION,
    AskUserQuestionMiddleware,
    FilesystemMiddleware,
    HumanInTheLoopMiddleware,
    PermissionPolicyMiddleware,
    PermissionRule,
    make_interaction_request,
)

from freestudio_runtime import LOCKED_FREECHAIN_VERSION


def test_locked_freechain_version() -> None:
    assert LOCKED_FREECHAIN_VERSION == "0.1.4"
    assert freechain.__version__ == "0.1.4"


def test_required_middlewares_and_protocol_are_available() -> None:
    assert HumanInTheLoopMiddleware is not None
    assert FilesystemMiddleware is not None
    assert PermissionPolicyMiddleware is not None
    assert PermissionRule("read", "*", "allow").effect == "allow"
    assert AskUserQuestionMiddleware is not None
    assert INTERACTION_PROTOCOL_VERSION == 1

    request = make_interaction_request(
        kind="question",
        title="Smoke question",
        questions=[{"id": "ok", "label": "Ready?", "type": "boolean"}],
    )
    assert request["kind"] == "question"
