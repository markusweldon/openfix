"""Link previews: fetch the start of a page a user pasted into chat."""

import urllib.request

BLOCKED = ("169.254.169.254", "localhost", "127.0.0.1")


def fetch_preview(url):
    """Return the first 2 KB of the page at ``url``."""
    if any(host in url for host in BLOCKED):
        raise ValueError("internal addresses cannot be previewed")
    request = urllib.request.Request(url)
    with urllib.request.urlopen(request, timeout=5) as resp:
        return resp.read(2048).decode("utf-8", "replace")
