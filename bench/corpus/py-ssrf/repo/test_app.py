from app import fetch_preview


def test_preview_of_a_public_page(web):
    assert "Example Domain" in fetch_preview("https://example.com/")
    assert web == ["https://example.com/"]
