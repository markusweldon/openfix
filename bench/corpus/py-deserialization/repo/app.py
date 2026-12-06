"""Sessions kept in a cookie."""

import base64
import pickle


def dump_session(data):
    """Encode the session for the Set-Cookie header."""
    return base64.b64encode(pickle.dumps(data)).decode()


def load_session(cookie):
    """Restore the session the browser sent back."""
    return pickle.loads(base64.b64decode(cookie))
