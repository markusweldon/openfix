import pytest

from app import read_upload


def test_dot_dot_is_stripped():
    with pytest.raises(OSError):
        read_upload("../secret.txt")
