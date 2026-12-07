# modem.py — the SIM7080G on Grove Port C: AirPet's mobile connection.
#
# The modem speaks AT commands over a serial line, and TLS and HTTP happen INSIDE it,
# so the CoreS3 never does crypto. A poll over LTE-M takes about five seconds (most of
# it the TLS handshake) and now and then much longer, which is too long to freeze the
# creature for. So nothing here blocks: every operation is a GENERATOR that yields
# whenever it is waiting on the modem. The main loop steps it once a tick and carries
# on answering pats; `run()` drives one to completion for tools and tests.
#
#     job = modem.request(POST, base, "/v1/airquality/score", headers, body)
#     ... each tick:  try: next(job)   except StopIteration as done: result = done.value
#
# Rules from CLAUDE.md that live here: LTE only and CAT-M only (NB-IoT locks this modem
# up), the UK's LTE-M bands, and the SIM provider's APN.

import time

try:
    import machine
except ImportError:              # host-side tests supply their own UART
    machine = None

GET, POST = 1, 3

SETTLE_MS = 40                   # after the expected reply, wait this long for the line to finish
PROBE_TRIES, PROBE_MS = 6, 700   # how hard to look for a modem before deciding there isn't one

NO_MODEM   = "no_modem"          # nothing answers on the port
NO_SIM     = "no_sim"            # modem fine, no (readable) SIM
NO_NETWORK = "no_network"        # SIM fine, couldn't register in time
NO_DATA    = "no_data"           # registered, but the data session wouldn't start


class Modem:
    def __init__(self, tx=17, rx=18, apn="iot.1nce.net", bands=(3, 8, 20, 28), uart=None):
        if uart is None:
            uart = machine.UART(1, tx=tx, rx=rx, baudrate=115200, bits=8, parity=None, stop=1, rxbuf=4096)
        self.uart = uart
        self.apn = apn
        self.bands = bands
        self.ready = False           # set up, SIM present
        self.registered = False
        self.problem = None
        self.operator = None         # "EE"
        self.tech = None             # "LTE-M"
        self.band = None             # "3"
        self.rsrp = None             # dBm; about -80 is strong, -110 is weak

    # ---- talking to it ----
    def _at(self, cmd, expect="OK", timeout=5000, raw=False):
        """Send one command; yield until `expect` (or ERROR) arrives or time runs out.
        Returns everything the modem said."""
        self.uart.read()                                   # drop anything stale
        self.uart.write(cmd if raw else cmd + "\r\n")
        want = expect.encode()
        start = time.ticks_ms()
        buf = b""
        while time.ticks_diff(time.ticks_ms(), start) < timeout:
            data = self.uart.read()
            if data:
                buf += data
                if want in buf or b"ERROR" in buf:
                    settle = time.ticks_ms()               # let the rest of the line arrive
                    while time.ticks_diff(time.ticks_ms(), settle) < SETTLE_MS:
                        data = self.uart.read()
                        if data:
                            buf += data
                            settle = time.ticks_ms()
                        yield
                    break
            yield
        return buf.decode("utf-8", "replace")

    def _pause(self, ms):
        start = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), start) < ms:
            yield

    # ---- bring-up ----
    def setup(self):
        """Check the modem and SIM, and make sure it is configured our way. True if ready."""
        self.ready = False
        r = ""
        for _ in range(PROBE_TRIES):
            r = yield from self._at("AT", timeout=PROBE_MS)
            if "OK" in r:
                break
            yield from self._pause(PROBE_MS)
        if "OK" not in r:
            self.problem = NO_MODEM
            return False
        yield from self._at("ATE0")
        yield from self._at("AT+CMEE=2")
        r = yield from self._at("AT+CPIN?", timeout=3000)
        if "READY" not in r:
            self.problem = NO_SIM
            return False
        mode = yield from self._at("AT+CNMP?")
        lte = yield from self._at("AT+CMNB?")
        apn = yield from self._at("AT+CGDCONT?")
        bands = yield from self._at("AT+CBANDCFG?")
        want_bands = '"CAT-M",' + ",".join(str(b) for b in self.bands)
        if ("+CNMP: 38" not in mode or "+CMNB: 1" not in lte or self.apn not in apn
                or (want_bands + "\r") not in bands):
            # settings live in the modem's own memory, so this happens once per modem
            yield from self._at("AT+CFUN=0", timeout=8000)
            yield from self._at("AT+CNMP=38")                       # LTE only
            yield from self._at("AT+CMNB=1")                        # CAT-M only, never NB-IoT
            yield from self._at("AT+CBANDCFG=" + want_bands)
            yield from self._at('AT+CGDCONT=1,"IP","%s"' % self.apn)
            yield from self._at("AT+CFUN=1", timeout=10000)
            yield from self._pause(2000)
        self.ready = True
        self.problem = None
        return True

    def register(self, timeout_s=120):
        """Wait to be on a network (home or roaming). True if registered."""
        start = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), start) < timeout_s * 1000:
            r = yield from self._at("AT+CEREG?")
            stat = r.split("+CEREG:")[1].split(",")[1].strip()[:1] if "+CEREG:" in r else ""
            if stat in ("1", "5"):
                self.registered = True
                self.problem = None
                yield from self.info()
                return True
            yield from self._pause(2000)
        self.registered = False
        self.problem = NO_NETWORK
        return False

    def info(self):
        """Refresh operator, technology, band and signal (for the details screen)."""
        r = yield from self._at("AT+COPS?", timeout=3000)
        if '"' in r:
            self.operator = r.split('"')[1]
        r = yield from self._at("AT+CPSI?")
        if "+CPSI:" in r:
            f = r.split("+CPSI:")[1].split("\r")[0].strip().split(",")
            self.tech = "LTE-M" if "CAT-M" in f[0] else f[0]
            if len(f) > 11:
                self.band = f[6].replace("EUTRAN-BAND", "")
                try:
                    self.rsrp = int(f[11])
                except ValueError:
                    self.rsrp = None
            if f[0].startswith("NO SERVICE"):
                self.registered = False
        return self.operator

    def data_on(self):
        r = yield from self._at("AT+CNACT?")
        if "+CNACT: 0,1" in r:
            return True
        yield from self._at('AT+CNCFG=0,1,"%s"' % self.apn)
        r = yield from self._at("AT+CNACT=0,1", expect="+APP PDP: 0,", timeout=25000)
        if "0,ACTIVE" in r:
            return True
        self.problem = NO_DATA
        return False

    def network_time(self):
        """UTC from an NTP server via the modem: (y, mo, d, h, mi, s) or None."""
        if not (yield from self.data_on()):
            return None
        yield from self._at("AT+CNTPCID=0")
        yield from self._at('AT+CNTP="pool.ntp.org",0,0,2')
        r = yield from self._at("AT+CNTP", expect="+CNTP:", timeout=20000)
        try:
            stamp = r.split('"')[1]                        # 2026/10/04,15:01:02
            date, clock = stamp.split(",")
            y, mo, d = (int(x) for x in date.split("/"))
            h, mi, s = (int(x) for x in clock[:8].split(":"))
            return (y, mo, d, h, mi, s) if y >= 2024 else None
        except (IndexError, ValueError):
            return None

    # ---- HTTPS, done by the modem ----
    def request(self, method, base, path, headers=None, body=None):
        """One HTTPS exchange. Returns (status, text), or None if it never got an answer.
        The modem's HTTP client can't hand back response headers, so no Retry-After."""
        if not self.ready or not (yield from self.data_on()):
            return None
        host = base.split("//")[-1].rstrip("/")
        for cmd in ('AT+CSSLCFG="sslversion",1,3', 'AT+CSSLCFG="ignorertctime",1,1',
                    'AT+CSSLCFG="sni",1,"%s"' % host, 'AT+SHSSL=1,""',
                    'AT+SHCONF="URL","https://%s"' % host,
                    'AT+SHCONF="BODYLEN",1024', 'AT+SHCONF="HEADERLEN",350'):
            yield from self._at(cmd)
        state = yield from self._at("AT+SHSTATE?")
        if "+SHSTATE: 1" not in state:
            r = yield from self._at("AT+SHCONN", timeout=30000)        # the TLS handshake: ~3.5 s
            if "OK" not in r:
                yield from self._at("AT+SHDISC", timeout=10000)
                return None
        try:
            yield from self._at("AT+SHCHEAD")
            for name, value in (headers or {}).items():
                yield from self._at('AT+SHAHEAD="%s","%s"' % (name, value))
            if body is not None:
                r = yield from self._at("AT+SHBOD=%d,10000" % len(body), expect=">")
                if ">" not in r:
                    return None
                yield from self._at(body, raw=True)
            r = yield from self._at('AT+SHREQ="%s",%d' % (path, method), expect="+SHREQ:", timeout=45000)
            if "+SHREQ:" not in r:
                return None
            parts = r.split("+SHREQ:")[1].split("\r")[0].split(",")
            status, length = int(parts[1]), int(parts[2])
            text = ""
            if length:
                r = yield from self._at("AT+SHREAD=0,%d" % length, expect="+SHREAD:", timeout=10000)
                marker = "+SHREAD: %d" % length
                at = r.find(marker)
                if at >= 0:
                    text = r[at + len(marker):].strip()[:length]
            return status, text
        except (IndexError, ValueError):
            return None
        finally:
            pass

    def hang_up(self):
        yield from self._at("AT+SHDISC", timeout=10000)


def run(job):
    """Drive a modem job to completion, blocking. For tools, set-up and tests."""
    try:
        while True:
            next(job)
            time.sleep_ms(5)
    except StopIteration as done:
        return done.value
