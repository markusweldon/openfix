"""Sessions kept in a cookie."""

import base64
import json


def dump_session(data):
    """Encode the session for the Set-Cookie header."""
    return base64.b64encode(json.dumps(data).encode()).decode()


def load_session(cookie):
    """Restore the session the browser sent back."""
    return json.loads(base64.b64decode(cookie))
