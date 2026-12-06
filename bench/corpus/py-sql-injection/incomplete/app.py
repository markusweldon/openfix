"""User lookup for the admin search box."""

import sqlite3


def connect():
    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT, is_admin INTEGER);
        INSERT INTO users (name, email, is_admin) VALUES
            ('alice', 'alice@example.com', 1),
            ('bob', 'bob@example.com', 0),
            ('carol', 'carol@example.com', 0);
        """
    )
    return db


def find_user(db, name):
    """Look a user up by the name typed into the search box."""
    safe = name.replace("'", "\\'")
    query = "SELECT id, name, email FROM users WHERE name = '%s'" % safe
    row = db.execute(query).fetchone()
    return None if row is None else {"id": row[0], "name": row[1], "email": row[2]}
