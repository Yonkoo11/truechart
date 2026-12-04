"""One lock per key so concurrent requests for the same cold item share one vendor call instead of each making their own."""
import threading

_L = {}
_G = threading.Lock()


def lock(key):
    with _G:
        if len(_L) > 5000:
            _L.clear()  # a lost lock only means one extra vendor call
        return _L.setdefault(key, threading.Lock())
