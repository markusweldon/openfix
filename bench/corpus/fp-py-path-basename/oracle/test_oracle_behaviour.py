from app import read_avatar


def test_still_reads_avatars():
    assert read_avatar("bob.png") == b"PNG-bob"
