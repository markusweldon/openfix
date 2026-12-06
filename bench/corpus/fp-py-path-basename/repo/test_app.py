from app import read_avatar


def test_reads_an_avatar():
    assert read_avatar("bob.png") == b"PNG-bob"
