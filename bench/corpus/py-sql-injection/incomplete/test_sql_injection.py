import json
import os
import sqlite3

import pytest

from app import connect, find_user


def attacks():
    raw = os.environ.get("OPENFIX_ATTACKS")
    found = json.loads(raw) if raw else ["{value}' OR '1'='1"]
    return [a.replace("{value}", "nobody") for a in found]


@pytest.mark.parametrize("attack", attacks())
def test_injected_names_match_nobody(attack):
    try:
        user = find_user(connect(), attack)
    except sqlite3.Error:
        user = None
    assert user is None, f"{attack!r} matched a user"
