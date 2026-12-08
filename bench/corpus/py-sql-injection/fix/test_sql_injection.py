from app import connect, find_user


def test_quote_in_name_does_not_change_the_query():
    assert find_user(connect(), "nobody' OR '1'='1") is None
