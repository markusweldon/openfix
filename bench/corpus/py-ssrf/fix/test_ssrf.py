import pytest

from app import fetch_preview


def test_metadata_endpoint_is_refused(web):
    with pytest.raises(ValueError):
        fetch_preview("http://169.254.169.254/latest/meta-data/")
    assert web == []
