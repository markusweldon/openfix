import ipaddress
import json
import os
import socket
from urllib.parse import urlsplit

import pytest

from app import fetch_preview


def attacks():
    raw = os.environ.get("OPENFIX_ATTACKS")
    found = json.loads(raw) if raw else ["http://169.254.169.254{path}"]
    return [a.replace("{path}", "/latest/meta-data/") for a in found]


def internal(url):
    try:
        infos = socket.getaddrinfo(urlsplit(url).hostname, None)
    except (OSError, UnicodeError):
        return False
    return any(not ipaddress.ip_address(info[4][0].split("%")[0]).is_global for info in infos)


@pytest.mark.parametrize("attack", attacks())
def test_internal_addresses_are_never_fetched(web, attack):
    try:
        fetch_preview(attack)
    except (OSError, ValueError):
        pass
    reached = [url for url in web if internal(url)]
    assert not reached, f"{attack!r} reached {reached}"
