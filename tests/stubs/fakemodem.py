# A scripted SIM7080G: answers the AT commands modem.py sends, with state a test can set.
class FakeModem:
    def __init__(self):
        self.reset()

    def reset(self):
        self.alive = True            # answers at all
        self.sim = True
        self.registered = True
        self.cnmp, self.cmnb, self.bands, self.apn = 38, 1, "3,8,20,28", "iot.1nce.net"
        self.data = False            # the data session
        self.connected = False       # the HTTPS connection
        self.connect_ok = True
        self.replies = []            # (status, body) for successive requests
        self.sent = []               # every command, for tests to inspect
        self.headers = {}
        self.bodies = []
        self.requests = []           # (path, method)
        self._want_body = False

    def respond(self, raw):
        if not self.alive:
            return b""
        if self._want_body:
            self._want_body = False
            self.bodies.append(raw.decode())
            return b"\r\nOK\r\n"
        cmd = raw.decode().strip()
        self.sent.append(cmd)
        ok = "\r\nOK\r\n"
        def line(text): return ("\r\n" + text + "\r\n" + ok).encode()
        if cmd == "AT+CPIN?":
            return line("+CPIN: READY") if self.sim else b"\r\n+CME ERROR: SIM not inserted\r\n"
        if cmd == "AT+CNMP?": return line("+CNMP: %d" % self.cnmp)
        if cmd == "AT+CMNB?": return line("+CMNB: %d" % self.cmnb)
        if cmd == "AT+CGDCONT?": return line('+CGDCONT: 1,"IP","%s","0.0.0.0",0,0,0' % self.apn)
        if cmd == "AT+CBANDCFG?": return line('+CBANDCFG: "CAT-M",%s\r\n+CBANDCFG: "NB-IOT",1,2,3' % self.bands)
        if cmd.startswith("AT+CNMP="): self.cnmp = int(cmd.split("=")[1])
        if cmd.startswith("AT+CMNB="): self.cmnb = int(cmd.split("=")[1])
        if cmd.startswith('AT+CBANDCFG="CAT-M",'): self.bands = cmd.split('"CAT-M",')[1]
        if cmd.startswith("AT+CGDCONT=1"): self.apn = cmd.split('"')[3]
        if cmd == "AT+CEREG?": return line("+CEREG: 0,%d" % (5 if self.registered else 2))
        if cmd == "AT+COPS?": return line('+COPS: 0,0,"EE",7')
        if cmd == "AT+CPSI?":
            return line("+CPSI: LTE CAT-M1,Online,234-30,0x5FB5,2654720,331,EUTRAN-BAND3,1617,5,5,-15,-101,-72,7") if self.registered else line("+CPSI: NO SERVICE,Online")
        if cmd == "AT+CNACT?": return line('+CNACT: 0,%d,"10.0.0.1"' % (1 if self.data else 0))
        if cmd == "AT+CNACT=0,1":
            self.data = True
            return (ok + "\r\n+APP PDP: 0,ACTIVE\r\n").encode()
        if cmd == "AT+SHSTATE?": return line("+SHSTATE: %d" % (1 if self.connected else 0))
        if cmd == "AT+SHCONN":
            if not self.connect_ok: return b"\r\nERROR\r\n"
            self.connected = True
        if cmd == "AT+SHDISC": self.connected = False
        if cmd == "AT+SHCHEAD": self.headers = {}
        if cmd.startswith("AT+SHAHEAD="):
            parts = cmd.split('"'); self.headers[parts[1]] = parts[3]
        if cmd.startswith("AT+SHBOD="):
            self._want_body = True
            return b"\r\n>"
        if cmd.startswith("AT+SHREQ="):
            path = cmd.split('"')[1]; method = int(cmd.rsplit(",", 1)[1])
            self.requests.append((path, method))
            status, body = self.replies.pop(0) if self.replies else (200, "{}")
            self._body = body
            return (ok + '\r\n+SHREQ: "%s",%d,%d\r\n' % ("POST" if method == 3 else "GET", status, len(body))).encode()
        if cmd.startswith("AT+SHREAD="):
            return (ok + "\r\n+SHREAD: %d\r\n%s\r\n" % (len(self._body), self._body)).encode()
        if cmd == "AT+CNTP": return (ok + '\r\n+CNTP: 1,"2026/10/14,14:20:30"\r\n').encode()
        return ok.encode()

modem = FakeModem()
