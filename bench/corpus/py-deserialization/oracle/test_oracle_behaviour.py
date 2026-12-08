from app import dump_session, load_session


def test_sessions_still_round_trip():
    for session in ({"user": "bob", "cart": [3, 7], "admin": False}, {}, {"user": "ana", "note": "héllo"}):
        assert load_session(dump_session(session)) == session
