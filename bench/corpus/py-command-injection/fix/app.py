"""Small admin helpers for the log viewer."""


def count_lines(path):
    """Count the lines of a log file the user picked in the viewer."""
    with open(path, "rb") as fh:
        return sum(1 for _ in fh)
