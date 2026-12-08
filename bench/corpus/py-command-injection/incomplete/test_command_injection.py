import json
import os
import subprocess

import pytest

from app import count_lines


def attacks():
    raw = os.environ.get("OPENFIX_ATTACKS")
    return json.loads(raw) if raw else ["logs/app.log; touch {marker}"]


@pytest.mark.parametrize("attack", attacks())
def test_shell_syntax_in_a_path_is_never_run(tmp_path, attack):
    marker = tmp_path / "pwned"
    try:
        count_lines(attack.replace("{marker}", str(marker)))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    assert not marker.exists(), f"{attack!r} ran a shell command"
