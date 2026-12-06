"""The user list in the admin panel."""

import sqlite3

SORTABLE = ("name", "email", "created")


def connect():
    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE users (name TEXT, email TEXT, created TEXT);
        INSERT INTO users VALUES
            ('carol', 'a@example.com', '2024-03-01'),
            ('alice', 'c@example.com', '2024-01-01'),
            ('bob', 'b@example.com', '2024-02-01');
        """
    )
    return db


def list_users(db, sort="name"):
    """Names in the order the user picked from the column headers."""
    if sort not in SORTABLE:
        raise ValueError(f"cannot sort by {sort!r}")
    return [row[0] for row in db.execute(f"SELECT name FROM users ORDER BY {sort}")]
