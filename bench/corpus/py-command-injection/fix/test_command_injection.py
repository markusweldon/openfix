import pytest

from app import count_lines


def test_shell_syntax_is_not_run(tmp_path):
    marker = tmp_path / "pwned"
    with pytest.raises(OSError):
        count_lines(f"logs/app.log; touch {marker}")
    assert not marker.exists()
