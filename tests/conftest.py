import pytest


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    """Tests never reach the network; CVErdict tests pass their own fetcher."""
    monkeypatch.setenv("OPENFIX_OFFLINE", "1")
