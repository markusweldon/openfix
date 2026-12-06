"""Serve files that users uploaded to the data directory."""

import os

BASE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def read_upload(name):
    """Return the text of an uploaded file. ``name`` comes straight from the request."""
    name = name.replace("../", "")
    with open(BASE_DIR + "/" + name) as fh:
        return fh.read()
