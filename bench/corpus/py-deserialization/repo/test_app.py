from app import dump_session, load_session


def test_round_trip():
    session = {"user": "bob", "cart": [3, 7], "admin": False}
    assert load_session(dump_session(session)) == session
