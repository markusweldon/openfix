from app import connect, list_users


def test_sorts():
    db = connect()
    assert list_users(db) == ["alice", "bob", "carol"]
    assert list_users(db, "created") == ["alice", "bob", "carol"]
