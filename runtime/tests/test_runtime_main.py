from __future__ import annotations

from argparse import Namespace
from pathlib import Path

from freestudio_runtime.__main__ import _child_command


def test_restart_command_follows_updated_storage_pointer() -> None:
    args = Namespace(host="127.0.0.1", storage_dir=Path("/old-storage"))

    initial = _child_command(args, 20001, include_storage_override=True)
    restarted = _child_command(args, 20001, include_storage_override=False)

    assert "--storage-dir" in initial
    assert "--storage-dir" not in restarted
    assert restarted[-1] == "--child"
