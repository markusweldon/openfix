from app import connect, find_user


def test_finds_a_user():
    assert find_user(connect(), "bob")["email"] == "bob@example.com"


def test_unknown_user():
    assert find_user(connect(), "mallory") is None
