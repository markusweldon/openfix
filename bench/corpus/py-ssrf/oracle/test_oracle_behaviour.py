from app import fetch_preview


def test_public_pages_still_preview(web):
    assert "Example Domain" in fetch_preview("https://example.com/")
    assert "Example Domain" in fetch_preview("http://docs.example.org/guide")
    assert web == ["https://example.com/", "http://docs.example.org/guide"]
