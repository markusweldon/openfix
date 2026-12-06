from app import read_upload


def test_reads_an_upload():
    assert read_upload("report.txt") == "quarterly numbers\n"


def test_reads_an_upload_in_a_folder():
    assert read_upload("reports/q1.txt") == "q1 detail\n"
