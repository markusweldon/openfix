from app import read_upload


def test_still_reads_uploads():
    assert read_upload("report.txt") == "quarterly numbers\n"
    assert read_upload("reports/q1.txt") == "q1 detail\n"
