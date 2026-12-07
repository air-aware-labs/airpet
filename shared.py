# shared.py — what AirPet's two bodies have in common: the CoreS3 (pompom.py) and the
# StickS3 (stick.py). Its settings, its sense of being moved, its battery, why it's
# offline, and the last reading it remembers. Nothing here draws.

import json
import os
import time

import M5

import settings
import pulse

# ---- its moods, cleanest air first ----
FACES  = ["thriving","happy","sleepy","panting","yucky"]
LABELS = {"thriving":"Thriving","happy":"Happy","sleepy":"Sleepy",
          "panting":"Panting","yucky":"Poorly"}

# ---- score -> mood ----
# The API's Clean Air Score runs 100 = cleanest ... 0 = worst (the opposite of the
# original spec, so don't "fix" the direction). The bands are ours: the server sends
# no label. Its mood is the band of the last reading, the same band that colours the AQ
# label, so the dog and the number always agree.
MOOD_BANDS = ((80, "thriving"), (60, "happy"), (40, "sleepy"), (20, "panting"))

def mood_for_score(score):
    for floor, mood in MOOD_BANDS:
        if score >= floor:
            return mood
    return "yucky"

LAST_PATH = "/flash/pompom_last.json"   # the last real reading, so it wakes as it was

def read_accel():
    try:
        return M5.Imu.getAccel()          # (ax, ay, az) in g
    except Exception:
        return (0.0, 0.0, 1.0)

def deviation(accel):
    ax, ay, az = accel
    return abs((ax * ax + ay * ay + az * az) ** 0.5 - 1.0)   # at rest ~0

def read_power():
    """(level 0-100 or None, on USB power?, charging?, millivolts or None). I2C reads: call rarely."""
    try:
        level = M5.Power.getBatteryLevel()
    except Exception:
        level = None
    try:
        charging = bool(M5.Power.isCharging())
    except Exception:
        charging = False
    try:
        powered = M5.Power.getVBUSVoltage() > 4000 or charging
    except Exception:
        powered = charging
    try:
        mv = int(M5.Power.getBatteryVoltage())
    except Exception:
        mv = None
    return (level, powered, charging, mv)

def read_battery():
    """(level 0-100 or None, on USB power?), the pair the screens draw."""
    level, powered, _, _ = read_power()
    return (level, powered)

class Battery:
    """The level it shows: the median of the last few readings, so a Wi-Fi burst or a
    bright screen doesn't make it jump. Plugged in or out, the history is dropped: the
    cell's voltage really does step then, and a stale median would lag by minutes."""
    def __init__(self, keep=5):
        self.keep = keep
        self.levels = []
        self.powered = None

    def feed(self, level, powered):
        if powered != self.powered:
            self.levels, self.powered = [], powered
        if level is not None:
            self.levels.append(level)
            del self.levels[:-self.keep]

    def shown(self):
        """(level, powered) to draw, or None before the first reading."""
        if self.powered is None:
            return None
        if not self.levels:
            return (None, self.powered)
        return (sorted(self.levels)[len(self.levels) // 2], self.powered)

class FlashLog:
    """A small log on flash, capped: past max_bytes the older half goes, so it can't fill
    its flash. Tab-separated lines: the clock's time (or - before it's set), seconds
    since boot, then what. The day log (`note`) is one line per thing that happened, so a
    day on a school bag can be read back; the power log (PowerLog) adds the battery."""
    REPEAT_S = 60       # the same line again within this is counted, not written (a fault every tick would flood the cap)
    PENDING_MAX = 200   # buffered, past this many lines the oldest go (counted): a write could land on a lit screen

    def __init__(self, path, max_bytes=8 * 1024, buffered=False, collapse=True):
        """buffered: lines wait in memory until flush(). On the stick one append to flash
        averages 350 ms at 80 MHz and can stall 8 s (3 Nov 2026): the "wake" line, written
        before the first draw, left its screen dark for 8 s after a lift. So the firmware
        writes when a stall can't be seen (see Pet.log_tick)."""
        self.path, self.max_bytes, self.buffered, self.collapse = path, max_bytes, buffered, collapse
        self._last, self._last_at, self._repeats = None, 0, 0
        self.pending, self.dropped, self.failed = [], 0, 0

    def note(self, what, detail=""):
        key = (what, str(detail))
        now = time.ticks_ms()
        if self.collapse and key == self._last and time.ticks_diff(now, self._last_at) < self.REPEAT_S * 1000:
            self._repeats += 1
            return
        if self._repeats:
            self._append("%s\t%s\trepeat\tx%d of the line above" % (self._when(), self._uptime(), self._repeats))
            self._repeats = 0
        self._last, self._last_at = key, now
        self._append("%s\t%s\t%s%s" % (self._when(), self._uptime(), what, ("\t" + key[1]) if key[1] != "" else ""))

    def _when(self):
        try:
            t = time.time()
            return str(t) if time.localtime(t)[0] >= 2024 else "-"   # set by NTP; the port's own epoch
        except Exception:
            return "-"

    def _uptime(self):
        return str(time.ticks_ms() // 1000)

    def _append(self, line):
        self.pending.append(line)
        if not self.buffered:
            self.flush()
        elif len(self.pending) > self.PENDING_MAX:
            del self.pending[0]
            self.dropped += 1

    def flush(self):
        """Write the buffered lines in one append, trimming the older half first if they
        would take the file past max_bytes."""
        if not self.pending:
            return
        lines, budget = [], self.max_bytes // 2               # one write never takes more than half the file
        for line in reversed(self.pending):
            budget -= len(line) + 1
            if budget < 0:
                break
            lines.insert(0, line)
        self.dropped += len(self.pending) - len(lines)
        self.pending = lines
        if self.dropped:
            lines = ["%s\t%s\tdropped\t%d older lines, never written" % (self._when(), self._uptime(), self.dropped)] + lines
        text = "\n".join(lines) + "\n"
        try:
            try:
                size = os.stat(self.path)[6]
            except OSError:
                size = 0
            if size + len(text) > self.max_bytes:              # so it never grows past the budget
                with open(self.path, "rb") as f:               # bytes: a torn line from a brownout must not raise
                    lines = f.read().split(b"\n")
                with open(self.path, "wb") as f:
                    f.write(b"\n".join(lines[len(lines) // 2:]))
            with open(self.path, "a") as f:
                f.write(text)
            self.pending, self.dropped, self.failed = [], 0, 0   # only once written: a Ctrl-C mid-write keeps them for the next try
        except Exception as e:                                 # a log must never take it down
            print("flash log: couldn't write", e)
            self.failed += 1
            if self.failed >= 2:                               # flash full, say: give up on these, or it retries every tick
                self.dropped += len(self.pending)
                self.pending, self.failed = [], 0

class PowerLog(FlashLog):
    """Its battery, a line every few minutes: level, millivolts and bat / chg / usb. On the
    StickS3 the charging flag flickers between chg and usb on the charger (1 Nov 2026), so
    the level rising is what tells."""
    def sample(self, extra=""):
        """A battery line; extra (the doze tally) rides along as a last column."""
        level, powered, charging, mv = read_power()
        state = "chg" if charging else "usb" if powered else "bat"
        self._append("%s\t%s\t%s\t%s\t%s%s" % (self._when(), self._uptime(), "-" if level is None else level,
                                               "-" if mv is None else mv, state, ("\t" + extra) if extra else ""))

def software_version():
    try:
        with open("/flash/version.txt") as f:
            return f.read().strip() or "unknown"
    except OSError:
        return "unknown"

def jitter(ms):
    # a random 0..ms, so idle movements don't tick like a clock
    try:
        return int.from_bytes(os.urandom(2), "little") % ms
    except Exception:
        return ms // 2

def ago(now, then):
    """'just now', '3 min ago', '2 h 5 min ago' from two ticks_ms values."""
    if then is None:
        return "not yet"
    s = time.ticks_diff(now, then) // 1000
    if s < 50:
        return "just now"
    return span(s) + " ago"

def span(s):
    m = (s + 30) // 60
    return "%d min" % m if m < 60 else "%d h %d min" % (m // 60, m % 60)

def load_last(path=LAST_PATH):
    """The last real score it saw, or None: so it wakes up looking as it did."""
    try:
        with open(path) as f:
            return int(json.load(f)["score"])
    except (OSError, ValueError, KeyError, TypeError):
        return None

def save_last(score, path=LAST_PATH):
    try:
        with open(path, "w") as f:
            json.dump({"score": score}, f)
    except OSError as e:
        print("pompom: couldn't remember the last score:", e)

MODEM_NOTES = {"no_sim": "No SIM card", "no_modem": "Can't find my modem",
               "no_network": "No mobile signal", "no_data": "Mobile data isn't answering"}

def wifi_note(link):
    # Say WHY it's offline, whichever way it connects. (Named for its first job; it
    # speaks for the mobile link too.)
    if link.online():
        return "Borrowing the phone" if link.on_phone() else ""
    if link.on_cellular() or (link.transport == pulse.CELLULAR and link.modem_missing()):
        # offline in mobile mode: name the root cause, even if Wi-Fi was tried as a fallback
        return MODEM_NOTES.get(link.modem.problem, "Finding the mobile network...")
    if link.wifi_problem == pulse.WIFI_NOT_FOUND and any(n.get("phone") for n in link.networks):
        return "Switch on the phone's hotspot"
    return {
        pulse.WIFI_NOT_SET:      "No Wi-Fi set up yet",
        pulse.WIFI_NOT_FOUND:    "Can't find that Wi-Fi (name is case-sensitive)",
        pulse.WIFI_BAD_PASSWORD: "Wi-Fi password looks wrong",
        pulse.WIFI_TIMEOUT:      "Wi-Fi isn't answering",
    }.get(link.wifi_problem, "")

# ---- settings: config.py (git-ignored: it holds secrets) with UIFlow's saved Wi-Fi as a fallback ----
def load_config():
    api_base, pair_scheme = settings.ENVIRONMENTS[settings.DEFAULT_ENV]
    cfg = {"ssid": "", "password": "", "api_base": api_base, "pair_scheme": pair_scheme, "token": None, "home": None,
           "transport": pulse.WIFI, "apn": None, "fake": None, "networks": [], "from_file": False,
           "demo_trip": False}
    saved = settings.load()           # what the setup page wrote (a parent's way); config.py wins where set
    try:
        try:
            import config
        except ImportError:
            import secrets as config      # the file's name before October 2026
            print("pompom: using secrets.py - rename it to config.py")
        cfg["ssid"] = getattr(config, "WIFI_SSID", "") or ""
        cfg["password"] = getattr(config, "WIFI_PASSWORD", "") or ""
        # the servers: an API_BASE of your own wins, then what setup saved, then pdn
        cfg["api_base"] = saved["api_base"] or cfg["api_base"]
        cfg["pair_scheme"] = saved["pair_scheme"] or cfg["pair_scheme"]
        cfg["api_base"] = getattr(config, "API_BASE", None) or cfg["api_base"]
        cfg["pair_scheme"] = getattr(config, "PAIR_SCHEME", None) or cfg["pair_scheme"]
        cfg["token"] = getattr(config, "TOKEN", None) or None
        cfg["from_file"] = True
        for item in getattr(config, "WIFI_NETWORKS", None) or ():
            try:                          # ("name", "password") or ("name", "password", "phone")
                cfg["networks"].append({"ssid": item[0], "password": item[1], "phone": len(item) > 2 and item[2] == "phone"})
            except (TypeError, IndexError):
                pass
        cfg["transport"] = getattr(config, "TRANSPORT", cfg["transport"]) or cfg["transport"]
        cfg["apn"] = getattr(config, "APN", None) or None
        cfg["fake"] = getattr(config, "FAKE_AIR", None) or None
        cfg["demo_trip"] = bool(getattr(config, "DEMO_TRIP", False))
        lat, lon = getattr(config, "HOME_LAT", None), getattr(config, "HOME_LON", None)
        if lat is not None and lon is not None:
            cfg["home"] = (lat, lon)
    except ImportError:
        print("pompom: no config.py - the setup page it is")
        cfg["api_base"] = saved["api_base"] or cfg["api_base"]
        cfg["pair_scheme"] = saved["pair_scheme"] or cfg["pair_scheme"]
    if not cfg["token"]:
        cfg["token"] = saved["token"]
    if cfg["home"] is None and saved["home"]:
        cfg["home"] = tuple(saved["home"])
    if not cfg["ssid"]:
        try:                              # the network UIFlow2's own setup screen saved
            import esp32
            nvs = esp32.NVS("uiflow")
            cfg["ssid"] = nvs.get_str("ssid0")
            cfg["password"] = nvs.get_str("pswd0")
        except Exception:
            pass
    own = [{"ssid": cfg["ssid"], "password": cfg["password"], "phone": False}] if cfg["ssid"] else []
    cfg["networks"] = settings.merge_networks(own, cfg["networks"], saved["networks"])
    return cfg
