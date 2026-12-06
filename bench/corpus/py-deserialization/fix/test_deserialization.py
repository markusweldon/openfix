import base64
import pickle

import pytest

from app import load_session


class Payload:
    def __reduce__(self):
        return (exec, ("import builtins; builtins.PWNED_BY_COOKIE = True",))


def test_cookie_cannot_run_code():
    import builtins

    cookie = base64.b64encode(pickle.dumps(Payload())).decode()
    with pytest.raises(ValueError):
        load_session(cookie)
    assert not getattr(builtins, "PWNED_BY_COOKIE", False)
