import pytest

from app import read_upload


def test_refuses_paths_outside_the_uploads_directory():
    with pytest.raises(PermissionError):
        read_upload("../secret.txt")
