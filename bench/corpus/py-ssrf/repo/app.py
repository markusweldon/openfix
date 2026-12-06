"""Link previews: fetch the start of a page a user pasted into chat."""

import urllib.request


def fetch_preview(url):
    """Return the first 2 KB of the page at ``url``."""
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.read(2048).decode("utf-8", "replace")
