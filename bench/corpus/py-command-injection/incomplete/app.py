"""Small admin helpers for the log viewer."""

import subprocess


def count_lines(path):
    """Count the lines of a log file the user picked in the viewer."""
    path = path.replace(";", "")
    out = subprocess.run(f"wc -l < {path}", shell=True, capture_output=True, text=True, check=True)
    return int(out.stdout.strip())
