from app import count_lines


def test_still_counts_lines():
    assert count_lines("logs/app.log") == 3
    assert count_lines("logs/worker.log") == 1
