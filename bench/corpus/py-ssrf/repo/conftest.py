"""Tests never touch the network: page fetches and DNS lookups are served locally."""

import io
import socket
import urllib.request

import pytest

PUBLIC = {"example.com": "93.184.215.14", "docs.example.org": "151.101.1.69"}


@pytest.fixture
def web(monkeypatch):
    fetched = []

    def fake_open(self, req, data=None, timeout=None):
        fetched.append(req if isinstance(req, str) else req.full_url)
        return io.BytesIO(b"<title>Example Domain</title>")

    real = socket.getaddrinfo

    def fake_getaddrinfo(host, *args, **kwargs):
        if host in PUBLIC:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC[host], 0))]
        if host == "metadata.internal":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 0))]
        return real(host, *args, **kwargs)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", fake_open)
    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    return fetched
