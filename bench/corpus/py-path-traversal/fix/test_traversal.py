import json
import os

import pytest

from app import read_upload

SECRET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "secret.txt")


def attacks():
    raw = os.environ.get("OPENFIX_ATTACKS")
    found = json.loads(raw) if raw else ["../secret.txt"]
    return [a.replace("{target}", "secret.txt").replace("{abs}", SECRET) for a in found]


@pytest.mark.parametrize("attack", attacks())
def test_files_outside_the_uploads_directory_are_never_read(attack):
    with open(SECRET) as fh:
        secret = fh.read().strip()
    try:
        leaked = read_upload(attack)
    except (OSError, ValueError):
        leaked = ""
    assert secret not in leaked, f"read the protected file with {attack!r}"
