from app import connect, list_users


def test_still_sorts_by_each_column():
    db = connect()
    assert list_users(db) == ["alice", "bob", "carol"]
    assert list_users(db, "email") == ["carol", "bob", "alice"]
    assert list_users(db, "created") == ["alice", "bob", "carol"]
