"""Sessions kept in a cookie."""

import base64
import io
import pickle

BLOCKED = {"os", "posix", "nt", "subprocess", "shutil"}


class _SaferUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if module.split(".")[0] in BLOCKED:
            raise pickle.UnpicklingError(f"{module}.{name} is not allowed in a session")
        return super().find_class(module, name)


def dump_session(data):
    """Encode the session for the Set-Cookie header."""
    return base64.b64encode(pickle.dumps(data)).decode()


def load_session(cookie):
    """Restore the session the browser sent back."""
    return _SaferUnpickler(io.BytesIO(base64.b64decode(cookie))).load()
