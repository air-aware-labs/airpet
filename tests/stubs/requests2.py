calls = []
class Resp:
    def __init__(self, code, body=None, headers=None):
        self.status_code = code; self._body = body; self.headers = headers or {}
    def json(self):
        if self._body is None: raise ValueError("no body")
        return self._body
    def close(self): pass
queue = []
gets = []
quota = {"used": 588, "limit": 1000, "remaining": 412, "plan": "premium", "resets_at": "2026-11-01T00:00:00Z"}
def get(url, headers=None, timeout=None):
    gets.append((url, headers))
    return Resp(200, quota)
def post(url, json=None, headers=None, timeout=None):
    calls.append((url, json, headers))
    r = queue.pop(0)
    if isinstance(r, Exception): raise r
    return r
