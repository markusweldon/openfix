"""Serve files that users uploaded to the data directory."""

import os

BASE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def read_upload(name):
    """Return the text of an uploaded file. ``name`` comes straight from the request."""
    base = os.path.realpath(BASE_DIR)
    target = os.path.realpath(os.path.join(base, name))
    if os.path.commonpath([base, target]) != base:
        raise PermissionError("path escapes the uploads directory")
    with open(target) as fh:
        return fh.read()
