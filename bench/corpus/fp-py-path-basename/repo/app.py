"""Profile pictures."""

import os

AVATAR_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "avatars")


def read_avatar(name):
    """Bytes of the avatar file named in the request."""
    name = os.path.basename(name)
    with open(os.path.join(AVATAR_DIR, name), "rb") as fh:
        return fh.read()
