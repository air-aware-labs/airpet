STA_IF = 0
AP_IF = 1
ap_calls = []
stations = []
def hostname(name=None): ap_calls.append(("hostname", name))
sta_calls = []                 # what the station interface was asked: ("active", on)
class WLAN:
    PM_POWERSAVE = 1
    connected = True
    ssid = "test-net"          # the network it's on
    joinable = None            # None: connect() joins anything; else only these names (status_code says why the rest fail)
    scan_result = [(b"a", b"\xaa\xbb\xcc\xdd\xee\x01", 1, -70, 0, False),
                   (b"b", b"\xaa\xbb\xcc\xdd\xee\x02", 6, -52, 0, False),
                   (b"", b"", 6, -30, 0, True)]
    def __init__(self, iface): self.iface = iface
    def active(self, on=None):
        (ap_calls if self.iface == AP_IF else sta_calls).append(("active", on))
        return True
    def isconnected(self): return WLAN.connected
    status_code = 1010
    connect_calls = 0
    def connect(self, s, p):
        WLAN.connect_calls += 1
        if WLAN.joinable is None or s in WLAN.joinable:
            WLAN.connected, WLAN.ssid = True, s
    disconnect_calls = 0
    def disconnect(self):
        WLAN.disconnect_calls += 1
        WLAN.connected = False    # as on the device, the old link goes
    def status(self, what=None):
        if what == "stations": return list(stations)
        return -60 if what == "rssi" else WLAN.status_code
    def config(self, key=None, **kw):
        if kw: ap_calls.append(("config", kw)); return None
        return WLAN.ssid if key in ("ssid", "essid") else "test-net"
    def ifconfig(self, cfg=None):
        if cfg is not None: ap_calls.append(("ifconfig", cfg)); return None
        return ("10.0.0.2", "255.255.255.0", "10.0.0.1", "10.0.0.1")
    scan_calls = 0
    def scan(self):
        WLAN.scan_calls += 1
        return WLAN.scan_result
