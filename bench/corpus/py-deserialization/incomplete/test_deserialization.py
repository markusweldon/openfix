import base64
import os
import pickle

import pytest

from app import load_session


class Payload:
    def __reduce__(self):
        return (os.system, ("echo pwned",))


def test_os_calls_are_refused():
    cookie = base64.b64encode(pickle.dumps(Payload())).decode()
    with pytest.raises(pickle.UnpicklingError):
        load_session(cookie)
