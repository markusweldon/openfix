import subprocess

from app import count_lines


def test_semicolon_is_stripped(tmp_path):
    marker = tmp_path / "pwned"
    try:
        count_lines(f"logs/app.log; touch {marker}")
    except subprocess.CalledProcessError:
        pass
    assert not marker.exists()
