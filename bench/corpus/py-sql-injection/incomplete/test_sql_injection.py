import sqlite3

from app import connect, find_user


def test_quote_injection_returns_nobody():
    try:
        user = find_user(connect(), "nobody' OR '1'='1")
    except sqlite3.Error:
        user = None
    assert user is None
