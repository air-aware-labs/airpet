# A stand-in for sockets: the setup portal's listeners. Tests push requests in with
# `incoming` and read what was sent from `sent`.
AF_INET = 2; SOCK_STREAM = 1; SOCK_DGRAM = 2; SOL_SOCKET = 1; SO_REUSEADDR = 4
incoming = []          # (kind, bytes, addr) waiting to be served
sent = []              # (kind, bytes) the portal answered with
bound = []

class _Conn:
    def __init__(self, data): self.data, self.closed = data, False
    def settimeout(self, t): pass
    def recv(self, n):
        d, self.data = self.data, b""
        return d
    def send(self, data): sent.append((SOCK_STREAM, data)); return len(data)
    def close(self): self.closed = True

class socket:
    def __init__(self, family, kind): self.kind = kind
    def setsockopt(self, *a): pass
    def bind(self, addr): bound.append((self.kind, addr))
    def listen(self, n): pass
    def setblocking(self, flag): pass
    def close(self): pass
    def accept(self):
        for i, (kind, data, addr) in enumerate(incoming):
            if kind == SOCK_STREAM:
                incoming.pop(i)
                return _Conn(data), addr
        raise OSError(11)
    def recvfrom(self, n):
        for i, (kind, data, addr) in enumerate(incoming):
            if kind == SOCK_DGRAM:
                incoming.pop(i)
                return data, addr
        raise OSError(11)
    def sendto(self, data, addr): sent.append((SOCK_DGRAM, data))
