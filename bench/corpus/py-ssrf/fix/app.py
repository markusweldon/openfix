"""Link previews: fetch the start of a page a user pasted into chat."""

import ipaddress
import socket
import urllib.request
from urllib.parse import urlsplit


def _check(url):
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("only http(s) URLs can be previewed")
    for info in socket.getaddrinfo(parts.hostname, parts.port or 443):
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise ValueError(f"{parts.hostname} points to a private address")


def fetch_preview(url):
    """Return the first 2 KB of the page at ``url``."""
    _check(url)
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.read(2048).decode("utf-8", "replace")
