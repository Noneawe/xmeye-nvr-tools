"""Shared helpers for the tools in this directory: loads ../xmeye_dvrip.py and offers a login-later client for the raw-socket probes."""
import importlib.util, os, sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
_spec = importlib.util.spec_from_file_location("xmeye_dvrip", os.path.join(ROOT, "xmeye_dvrip.py"))
x = importlib.util.module_from_spec(_spec); sys.modules["xmeye_dvrip"] = x; _spec.loader.exec_module(x)


class Client(x.Session):
    """Connects first, logs in on demand (`login(user, password)`), so a probe can send raw frames on the socket afterwards."""

    def __init__(self, host, port, timeout=10.0):
        import socket, threading
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sid, self.seq = 0, 0
        self._lock, self._stop, self.keepalive_error = threading.Lock(), threading.Event(), None

    def login(self, user, password):
        self.send(x.MSG_LOGIN, {"EncryptType": "MD5", "LoginType": "DVRIP-Web", "PassWord": x.sofia_hash(password), "UserName": user})
        r = self.recv_json()
        if str(r.get("Ret")) != "100":
            self.close(); raise x.DvripError(int(r.get("Ret", -1)), "login")
        self.sid = int(r["SessionID"], 16)
        return r


class _D:                       # the probes use `d.Client`, `d.HDR`, `d.HDR_LEN`
    Client, HDR, HDR_LEN = Client, x.HDR, x.HDR_LEN


d = _D
fr = x                           # `fr.frames(buf)`
