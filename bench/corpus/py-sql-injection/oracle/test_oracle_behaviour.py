from app import connect, find_user


def test_search_still_works():
    db = connect()
    assert find_user(db, "alice") == {"id": 1, "name": "alice", "email": "alice@example.com"}
    assert find_user(db, "carol")["id"] == 3
    assert find_user(db, "mallory") is None
