# pulse.py — AirPet's link to AirTrack: Wi-Fi, the device-minted pairing token, and
# the score poll. Everything network-shaped lives here so pompom.py stays about the
# creature. See CLAUDE.md, "The API, as AirPet uses it", for the API contract this implements.
#
# Two ways to hold a credential:
#   - a token baked in from config.py — the maker flow: redeem a pairing code with
#     curl on a laptop, paste the token in, upload. This is how AirPet pairs
#     today, as any third party would (CLAUDE.md, "The API");
#   - or, when QR pairing is switched on, the flow the Garmin watch uses: we mint a
#     128-bit token, show it as a deep-link QR, the app binds it, and the first 2xx on
#     our polls means "adopted". Off until the server makes it public.
# Either way the token IS the credential: hardware RNG, never logged, and a paired
# token is never rotated — it's the live bearer.

import json
import os
import time

import network
try:                       # at the top: an import inside a function costs 240 ms at 80 MHz on this build (2 Nov 2026)
    import _thread
except ImportError:
    _thread = None
try:
    import machine
except ImportError:
    machine = None
try:
    import ntptime
except ImportError:
    ntptime = None

try:
    import requests2 as requests            # UIFlow2's bundled client
except ImportError:                          # plain MicroPython
    import requests

STATE_PATH   = "/flash/pompom_state.json"
TOKEN_BYTES  = 16                            # 128 bits -> 32 hex chars, the shape the app expects
TOKEN_TTL_S  = 30 * 60                       # an unclaimed QR is re-minted after this (photo-replay window)
SCORE_PATH   = "/v1/airquality/score"
TOKEN_PATH   = "/v1/connections/token"      # redeem a pairing code for a token (the maker flow, on-device)
FORECAST_PATH = "/v1/airquality/forecast"      # hourly scores for a date at a point: the clock's ring
MAX_APS      = 10                            # strongest access points sent for geolocation
SCAN_REUSE_MS = 5000                          # a scan this fresh is reused rather than repeated (see Pulse._scan)
HTTP_TIMEOUT = 20

# How requests travel. Wi-Fi is always used to SCAN (that's how it's located); these say
# what carries the request itself.
WIFI     = "wifi"          # over Wi-Fi only
CELLULAR = "cellular"      # over the SIM7080G (modem.py); Wi-Fi only if there's no modem or SIM
AUTO     = "auto"          # Wi-Fi when it's connected, otherwise the modem

# Poll outcomes. The creature decides what to show; this module only classifies.
OK           = "ok"            # score + ttl came back; we're paired
UNPAIRED     = "unpaired"      # 401: nobody has adopted this token (yet, or any more)
FORBIDDEN    = "forbidden"     # 403: missing scope, or the owner isn't premium
NO_LOCATION  = "no_location"   # 422: the Wi-Fi scan resolved to nothing
THROTTLED    = "throttled"     # 429: rate limit / out of credits — honour retry_after
UNAVAILABLE  = "unavailable"   # 503: upstream down — keep the last mood
NO_NETWORK   = "no_network"    # no Wi-Fi, or the request never completed
BAD_PAYLOAD  = "bad_payload"   # 200 but not {score, ttl}

# Why Wi-Fi didn't join (Pulse.wifi_problem)
WIFI_NOT_SET      = "wifi_not_set"       # no SSID in config.py or UIFlow's NVS
WIFI_NOT_FOUND    = "wifi_not_found"     # no network of that name in range
WIFI_BAD_PASSWORD = "wifi_bad_password"
WIFI_TIMEOUT      = "wifi_timeout"
WIFI_SECURITY     = "wifi_security"      # found, but not with security it can match (an open network given a password, say)


def _fake_forecast(day):
    # pretend air's day: clean at night, a dip at each rush hour, so the ring has a shape
    import time as _t
    try:
        y, m, d = [int(p) for p in day.split("-")]
        start = _t.mktime((y, m, d, 0, 0, 0, 0, 0))
    except Exception:
        start = 0
    offset = 946684800 if _t.gmtime(0)[0] == 2000 else 0
    scores = [82 - (30 if h in (8, 9, 17, 18) else 12 if 10 <= h <= 16 else 0) for h in range(24)]
    return [start + offset + h * 3600 for h in range(24)], scores, "Pretend Town"


class Result:
    def __init__(self, status, score=None, ttl=None, retry_after=None, lat=None, lon=None):
        self.status = status
        self.score = score
        self.ttl = ttl
        self.retry_after = retry_after
        self.lat, self.lon = lat, lon            # where the scan was placed, to ~10 m; None if not sent

    def __repr__(self):
        return "Result(%s, score=%s, ttl=%s, retry_after=%s)" % (
            self.status, self.score, self.ttl, self.retry_after)


def run(job):
    """Drive a job (a generator) to completion, blocking. For tools and tests; the main
    loop steps jobs a tick at a time instead, so a slow mobile request can't freeze it."""
    try:
        while True:
            next(job)
            time.sleep_ms(5)
    except StopIteration as done:
        return done.value


BACKGROUND = True       # run blocking network calls in a thread (tests turn this off)

# FAKE_AIR: no network at all. Each poll takes FAKE_DELAY_MS (so the sniffing shows) and
# returns the next score from this list, which walks through every band and back so each
# sniff gives a different verdict. For demos and development with no Wi-Fi or modem.
FAKE_SCORES = (84, 90, 66, 48, 30, 12, 26, 44, 63, 79, 95)
FAKE_DELAY_MS = 1800

def background(fn):
    """A job that runs fn() off the main thread and yields until it's done.

    A Wi-Fi scan takes about three seconds and an HTTPS request another second, and both
    block. Run inline they freeze the creature mid-sniff; in a thread, the main loop keeps
    drawing (measured on the CoreS3: no stall over about 0.2 s). Only one job runs at a
    time, so nothing else touches the radio meanwhile. Falls back to running inline if
    threads aren't available."""
    box = {}
    def work():
        try:
            box["value"] = fn()
        except Exception as e:
            box["error"] = e
        box["done"] = True
    started = False
    if BACKGROUND:
        try:
            _thread.stack_size(16 * 1024)      # TLS needs room; the default is too small
            _thread.start_new_thread(work, ())
            started = True
        except Exception as e:
            print("pulse: no background thread, doing it inline:", e)
    if not started:
        work()
    while not box.get("done"):
        yield
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _percent_encode(text):
    # Keep the QR in alphanumeric-friendly territory: letters, digits and a few safe
    # marks pass through; everything else (spaces included) becomes %XX.
    out = ""
    for ch in text:
        if ch.isalpha() or ch.isdigit() or ch in "-._~":
            out += ch
        else:
            for b in ch.encode("utf-8"):
                out += "%%%02X" % b
    return out


def _mac(bssid):
    return ":".join("%02x" % b for b in bssid)


class Pulse:
    """One device's connection to the API. Construct once; call poll() on a schedule."""

    def __init__(self, api_base, pair_scheme, name="AirPet", token=None,
                 home=None, client="airpet", transport=WIFI, apn=None, fake=None):
        self.api_base = api_base.rstrip("/")
        self.pair_scheme = pair_scheme
        self.name = name
        self.token = token or None            # baked-in code-flow token (config.py)
        self.home = home                      # (lat, lon) fallback when the scan resolves to nothing
        self.last_place = None                # a fingerprint of where it last scanned (see poll_job)
        self.client = client
        self.wlan = network.WLAN(network.STA_IF)
        self.network = None                   # the known network it joined, if any (see connect_any)
        self.networks = []                    # every network it knows (see connect_any)
        self.resting = False                  # the radio switched off on purpose (see radio_off)
        self._last_scan = None                # (ticks, raw scan): a join's scan, reused by a sniff moments later
        self.tx_power = None                  # dBm cap to re-apply whenever the radio comes up, or None
        self.wifi_status = None               # the radio's own status code when the last join failed, for the logs
        # fake: None/False = real air. True = the built-in walk through the bands. A
        # number = always that score. A list or tuple = those scores, round and round.
        if fake is True:
            fake = FAKE_SCORES
        elif isinstance(fake, int) and not isinstance(fake, bool):
            fake = (fake,)
        self.fake = tuple(fake) if fake else None
        self._fake_at = 0
        self.transport = transport if not self.fake else WIFI
        self.modem = None
        if self.transport != WIFI:
            try:
                import modem
                self.modem = modem.Modem(apn=apn) if apn else modem.Modem()
            except Exception as e:           # no UART on this build, or no modem module
                print("pulse: no modem:", e)
                self.transport = WIFI
        self.clock_set = False
        self.wifi_problem = None
        self.last_aps = 0            # how many access points went into the last location fix
        self.last_source = None      # "wifi" or "home": what the last poll located it by
        self.state = self._load()
        self.ensure_token()

    # ---- persistence ----
    def _load(self):
        try:
            with open(STATE_PATH) as f:
                s = json.load(f)
            if isinstance(s, dict):
                return s
        except (OSError, ValueError):
            pass
        return {"token": None, "minted_at": 0, "paired": False}

    def _save(self):
        try:
            with open(STATE_PATH, "w") as f:
                json.dump(self.state, f)
        except OSError as e:
            print("pulse: could not save state:", e)

    # ---- the pairing token ----
    def ensure_token(self):
        # Mint on first use, and RE-mint only while unpaired and stale. Never rotate a
        # paired token (it's the live credential), and never rotate on every boot
        # either — the phone may have bound a token we haven't polled with yet.
        token = self.state.get("token")
        now = time.time()
        minted = self.state.get("minted_at", 0)
        stale = (now - minted > TOKEN_TTL_S) or (minted > now)   # clock went backwards
        if not token or (not self.state.get("paired") and stale):
            self.state["token"] = self._mint()
            self.state["minted_at"] = now
            self.state["paired"] = False
            self._save()

    @staticmethod
    def _mint():
        return "".join("%02x" % b for b in os.urandom(TOKEN_BYTES))

    @property
    def paired(self):
        return bool(self.fake) or bool(self.token) or bool(self.state.get("paired"))

    def pair_link(self):
        # <scheme>pair/<TOKEN>/<NAME> — token upper-case so the QR can use alphanumeric
        # mode for that stretch; the app lower-cases it before binding.
        return "%spair/%s/%s" % (self.pair_scheme, self.state["token"].upper(),
                                 _percent_encode(self.name))

    def _bearer(self):
        return self.token or self.state["token"]

    # ---- Wi-Fi ----
    def _on(self, ssid):
        # is the network it's connected to this one? (if the firmware can't say, assume so)
        try:
            return self.wlan.config("ssid") == ssid
        except Exception:
            return True

    def connect(self, ssid, password, timeout_s=15, rejoin=False, power_save=True):
        """Join Wi-Fi; returns True once connected to `ssid`. On failure, wifi_problem
        says why (WIFI_NOT_FOUND / WIFI_BAD_PASSWORD / WIFI_TIMEOUT / WIFI_NOT_SET) so the
        creature can say something more useful than "no Wi-Fi". rejoin=True joins afresh
        even if it's already on that network: setup does, so a wrong password shows. Setup
        also asks for no power save: a dozing radio may be why phones couldn't join its own
        network after EE WiFi (19 Dec 2026)."""
        self.wifi_problem = self.wifi_status = None
        self.radio_up()
        if self.wlan.isconnected() and not rejoin and self._on(ssid):
            return True
        if not ssid:
            self.wifi_problem = WIFI_NOT_SET
            return False
        try:
            # Abandon any attempt still pending: calling connect() on top of one raises
            # "Wifi Internal State Error", which used to take the whole loop down.
            self.wlan.disconnect()
        except OSError:
            pass
        # disconnect() returns before the old link is down. Wait for it, or the old
        # connection reads as the new one: setup called a made-up network joined.
        gone_by = time.ticks_add(time.ticks_ms(), 3000)
        while self.wlan.isconnected() and time.ticks_diff(gone_by, time.ticks_ms()) > 0:
            time.sleep_ms(100)
        try:
            self.wlan.connect(ssid, password)
        except OSError as e:
            print("pulse: wifi connect failed:", e)
            self.wifi_problem = WIFI_TIMEOUT
            return False
        deadline = time.ticks_add(time.ticks_ms(), timeout_s * 1000)
        while not (self.wlan.isconnected() and self._on(ssid)):
            if time.ticks_diff(deadline, time.ticks_ms()) < 0:
                self.wifi_problem = self._why_not()
                print("pulse: wifi failed:", self.wifi_problem)
                # Stop it trying: left alone the radio retries for ever, hopping channels,
                # and drags its own setup network with it, so the phone can't rejoin
                # (15 Oct 2026, after a wrong password).
                try:
                    self.wlan.disconnect()
                except OSError:
                    pass
                return False
            time.sleep_ms(200)
        if power_save:
            self._power_save()
        return True

    # ---- the radio itself ----
    def radio_up(self):
        """Switch the Wi-Fi radio on (it stays off between jobs on battery, see radio_off)."""
        self.wlan.active(True)
        self.resting = False
        if self.tx_power is not None:
            try:
                self.wlan.config(txpower=self.tx_power)
            except Exception as e:
                print("pulse: couldn't cap the Wi-Fi power:", e)

    def radio_off(self):
        """Switch the Wi-Fi radio off: connected and idle it draws tens of milliamps, and
        it only needs it for a sniff, a poll, its bag or the clock. online() is then
        False, and resting says it was on purpose, not a problem."""
        for step in (self.wlan.disconnect, lambda: self.wlan.active(False)):
            try:
                step()
            except Exception:
                pass
        self.network = None
        self.resting = True
        self._last_scan = None

    def _power_save(self):
        """Connected, let the radio doze between beacons (the firmware's default keeps
        the receiver on). The cost is a little latency on each request."""
        try:
            self.wlan.config(pm=network.WLAN.PM_POWERSAVE)
        except Exception as e:
            print("pulse: no Wi-Fi power save:", e)

    def _scan(self, keep=False):
        """The raw Wi-Fi scan. A join (keep=True) that fails leaves its scan behind for one
        use within SCAN_REUSE_MS, so the offline sniff behind it doesn't scan again: two
        scans back to back were six seconds. A join that succeeds clears it."""
        cached, self._last_scan = self._last_scan, None
        if cached and not keep and time.ticks_diff(time.ticks_ms(), cached[0]) < SCAN_REUSE_MS:
            return cached[1]
        aps = self.wlan.scan()
        if keep:
            self._last_scan = (time.ticks_ms(), aps)
        return aps

    def join_job(self, networks):
        """connect_any as a job, off the main thread: a scan and a join block for seconds."""
        return (yield from background(lambda: self.connect_any(networks)))

    def connect_any(self, networks, timeout_s=8):
        """Join whichever known network is in range: home before a phone's hotspot,
        strongest first within each. networks is [{"ssid", "password", "phone"}, ...].
        Returns True once connected; wifi_problem says why not."""
        self.wifi_problem = None
        self.networks = list(networks or ())
        self.radio_up()
        if self.wlan.isconnected():
            return True
        if not networks:
            self.wifi_problem = WIFI_NOT_SET
            return False
        try:
            seen = {}
            for ap in self._scan(keep=True):
                try:
                    name = ap[0].decode() if isinstance(ap[0], bytes) else str(ap[0])
                except Exception:
                    continue
                if name and (name not in seen or ap[3] > seen[name]):
                    seen[name] = ap[3]
        except OSError as e:
            print("pulse: scan failed:", e)
            seen = {}
        here = [n for n in networks if n["ssid"] in seen]
        if not here:
            self.wifi_problem = WIFI_NOT_FOUND
            self.network = None
            return False
        here.sort(key=lambda n: (1 if n.get("phone") else 0, -seen[n["ssid"]]))
        for n in here:
            if self.connect(n["ssid"], n["password"], timeout_s):
                self.network = n
                self._last_scan = None            # joined: the next scan must be fresh, not this one
                return True
        if self._last_scan:                       # the joins took their timeouts: keep the scan good for the look that follows
            self._last_scan = (time.ticks_ms(), self._last_scan[1])
        return False

    def look_for(self, ssid):
        """What a fresh scan says of one network: its strongest signal (dBm), channel and
        security code, or None if it isn't there. Only 2.4 GHz shows: the radio has no other."""
        best = None
        try:
            self.radio_up()
            for ap in self.wlan.scan():
                try:
                    name = ap[0].decode() if isinstance(ap[0], bytes) else str(ap[0])
                except Exception:
                    continue
                if name == ssid and (best is None or ap[3] > best["rssi"]):
                    best = {"rssi": ap[3], "channel": ap[2], "auth": ap[4]}
        except OSError as e:
            print("pulse: scan failed:", e)
        return best

    def scan_names(self):
        """The Wi-Fi networks in range by name, strongest first, for the setup page."""
        seen = {}
        try:
            self.radio_up()
            for ap in self._scan():
                try:
                    name = ap[0].decode() if isinstance(ap[0], bytes) else str(ap[0])
                except Exception:
                    continue
                if name and (name not in seen or ap[3] > seen[name]):
                    seen[name] = ap[3]
        except OSError as e:
            print("pulse: scan failed:", e)
        return sorted(seen, key=lambda n: -seen[n])

    def on_phone(self):
        """Connected through a phone's hotspot (the kit's way out of the house)."""
        return bool(self.network and self.network.get("phone") and self.wlan.isconnected())

    def drop_phone(self):
        """Let go of the phone's hotspot (after a walk) so the phone can switch it off."""
        if self.on_phone():
            try:
                self.wlan.disconnect()
            except OSError:
                pass
            self.network = None

    def redeem_job(self, code, name="AirPet"):
        """Turn a six-digit pairing code from the AirTrack app into a token: the code is
        the proof, no auth needed. Returns (status, token): "ok", "expired" (unknown or
        used code), "offline", or "failed"."""
        if not self.online() or self.on_cellular():
            return "offline", None
        try:
            r = yield from background(lambda: requests.post(self.api_base + TOKEN_PATH, json={"code": code, "name": name}, timeout=HTTP_TIMEOUT))
        except Exception as e:
            print("pulse: redeem failed:", e)
            return "offline", None
        try:
            try:
                body = r.json() or {}
            except Exception:
                # not AirTrack's JSON: a network's sign-in page answering in its place (19 Dec 2026)
                print("pulse: redeem got a page that isn't AirTrack's:", r.status_code)
                return "offline", None
            if r.status_code in (200, 201):
                token = body.get("token")
                if token:
                    self.token = token            # the settings file keeps it; the caller saves
                    return "ok", token
                return "failed", None
            if r.status_code in (400, 404, 410, 422):
                return "expired", None
            print("pulse: redeem refused:", r.status_code)
            return "failed", None
        except Exception:
            return "failed", None
        finally:
            try:
                r.close()
            except Exception:
                pass

    def _why_not(self):
        # ESP32 station statuses: 201 = no AP with that name (SSIDs are case-sensitive,
        # and the radio is 2.4 GHz only), 202 = wrong password, 210/211 = none with security
        # it can match.
        try:
            status = self.wifi_status = self.wlan.status()
        except Exception:
            return WIFI_TIMEOUT
        if status == 201:
            return WIFI_NOT_FOUND
        if status == 202:
            return WIFI_BAD_PASSWORD
        if status in (210, 211):
            return WIFI_SECURITY
        return WIFI_TIMEOUT

    def modem_missing(self):
        """Cellular was asked for but there is nothing to talk through: no modem on the
        port, or no SIM in it. (No signal is different: that can come back.)"""
        return self.modem is not None and self.modem.problem in ("no_modem", "no_sim")

    def on_cellular(self):
        """Will the next request go by the modem?"""
        if self.modem is None or self.transport == WIFI or self.modem_missing():
            return False            # with no modem or SIM, Wi-Fi is all there is
        return self.transport == CELLULAR or not self.wlan.isconnected()

    def online(self):
        if self.fake:
            return True             # pretend air needs no network
        if self.on_cellular():
            return self.modem.registered
        return self.wlan.isconnected()

    def bring_up_job(self):
        """Get the modem configured and on a network. A job: step it from the loop."""
        if self.modem is None:
            return False
        if not (yield from self.modem.setup()):
            return False
        return (yield from self.modem.register(90))

    def sync_clock_job(self):
        # Best effort, once: the history and the clock want real time across sleeps and
        # reboots, and the ESP32 boots with its clock at 2000-01-01 otherwise. Pretend
        # air still wants the real time, from Wi-Fi if there is any.
        if self.clock_set:
            return True
        if self.fake:
            if not self.wlan.isconnected():
                return False
        elif not self.online():
            return False
        if self.on_cellular():
            stamp = yield from self.modem.network_time()
            if stamp:
                try:
                    y, mo, d, h, mi, sec = stamp
                    machine.RTC().datetime((y, mo, d, 0, h, mi, sec, 0))
                    self.clock_set = True
                except Exception as e:
                    print("pulse: couldn't set the clock:", e)
            return self.clock_set
        try:
            ntptime.settime()
            self.clock_set = True
        except Exception as e:
            print("pulse: ntp failed:", e)
        return self.clock_set

    def sync_clock(self):
        return run(self.sync_clock_job())

    def scan(self):
        # Strongest first, MACs only — resolved to a coarse point server-side and
        # discarded there. Never log these: BSSIDs are location-revealing.
        try:
            self.radio_up()
            aps = self._scan()
        except OSError as e:
            print("pulse: scan failed:", e)
            return []
        aps = sorted(aps, key=lambda ap: ap[3], reverse=True)[:MAX_APS]
        return [{"mac": _mac(ap[1]), "rssi": ap[3]} for ap in aps if ap[1]]

    # ---- the poll ----
    def poll_job(self):
        """One poll: locate by Wi-Fi scan, ask for the score. A job, so a slow mobile
        request can be stepped from the main loop; over Wi-Fi it finishes at once."""
        if self.fake:
            start = time.ticks_ms()                    # long enough to see it sniff
            while time.ticks_diff(time.ticks_ms(), start) < FAKE_DELAY_MS:
                yield
            score = self.fake[self._fake_at % len(self.fake)]
            self._fake_at += 1
            self.last_aps, self.last_source = 0, "pretend"
            self.last_place = None
            return Result(OK, score=max(0, min(100, int(score))), ttl=3600)
        cell = self.on_cellular()
        if not self.online():
            return Result(NO_NETWORK)
        body = {"client": self.client}
        aps = yield from background(self.scan)
        self.last_aps = len(aps)
        # A fingerprint of this spot, for "have we moved on?" on a walk: hashes of the
        # networks in view, held in memory only and never stored, logged or sent.
        self.last_place = set(hash(ap["mac"]) for ap in aps) or None
        if aps:
            body["wifi"] = aps
            self.last_source = "wifi"
        elif self.home:
            body["lat"], body["lon"] = self.home
            self.last_source = "home"
        else:
            self.last_source = None
            return Result(NO_LOCATION)
        result = yield from self._send(body, cell)
        # A scan that resolves to nothing still has a home to fall back on.
        if result.status == NO_LOCATION and aps and self.home:
            self.last_source = "home"
            result = yield from self._send({"client": self.client, "lat": self.home[0], "lon": self.home[1]}, cell)
        if self.last_source == "home" and result.status == OK:
            result.lat, result.lon = self.home   # the server echoes no coordinates it was sent
        return result

    def poll(self):
        return run(self.poll_job())

    def look_job(self):
        """A sniff with no network: only the scan, for its bag (outing.Bag), to be scored
        later with score_job. Strongest first, MACs only: never log them."""
        aps = yield from background(self.scan)
        self.last_aps = len(aps)
        self.last_place = set(hash(ap["mac"]) for ap in aps) or None
        return aps

    def score_job(self, aps, when=None):
        """A sniff from its bag, scored now: the scan taken then, and when it was taken
        (ISO 8601; None for now, if its clock wasn't set). One credit, like a poll."""
        if self.fake:
            score = self.fake[self._fake_at % len(self.fake)]
            self._fake_at += 1
            return Result(OK, score=max(0, min(100, int(score))), ttl=3600)
        if not self.online():
            return Result(NO_NETWORK)
        if not aps:
            return Result(NO_LOCATION)
        body = {"client": self.client, "wifi": aps}
        if when:
            body["time"] = when
        return (yield from self._send(body, self.on_cellular()))

    def _send(self, body, cell):
        if not cell:
            return (yield from background(lambda: self._post(body)))
        import modem
        reply = yield from self.modem.request(
            modem.POST, self.api_base, SCORE_PATH,
            {"Authorization": "Bearer " + self._bearer(), "Content-Type": "application/json"},
            json.dumps(body))
        if reply is None:
            return Result(NO_NETWORK)
        code, text = reply
        try:
            data = json.loads(text) if text else None
        except ValueError:
            data = None
        return self._result(code, data, None)   # the modem can't pass on Retry-After

    def forecast_job(self, day, lat, lon, timezone="Europe/London"):
        """The hourly Clean Air Score at (lat, lon) for a local date ("YYYY-MM-DD"), for
        the clock. One credit. Returns (timestamps, scores, place) or None; with
        pretend air, a made-up day."""
        if self.fake:
            start = time.ticks_ms()
            while time.ticks_diff(time.ticks_ms(), start) < FAKE_DELAY_MS:
                yield
            return _fake_forecast(day)
        if not self.online() or lat is None or lon is None:
            return None
        body = {"date": day, "timezone": timezone, "latitude": lat, "longitude": lon}
        if self.on_cellular():
            import modem
            reply = yield from self.modem.request(
                modem.POST, self.api_base, FORECAST_PATH,
                {"Authorization": "Bearer " + self._bearer(), "Content-Type": "application/json"},
                json.dumps(body))
            if reply is None or reply[0] != 200:
                print("pulse: forecast failed:", None if reply is None else reply[0])
                return None
            try:
                data = json.loads(reply[1])
            except ValueError:
                return None
        else:
            data = yield from background(lambda: self._post_json(FORECAST_PATH, body))
        if not isinstance(data, dict):
            return None
        measures = data.get("measures") or {}
        return data.get("timestamps") or [], measures.get("clean_air_score") or [], data.get("location")

    def _post_json(self, path, body):
        # a plain POST over Wi-Fi: the decoded JSON on 200, else None (logged)
        try:
            r = requests.post(self.api_base + path, json=body, timeout=HTTP_TIMEOUT,
                              headers={"Authorization": "Bearer " + self._bearer()})
        except Exception as e:
            print("pulse: request failed:", e)
            return None
        try:
            if r.status_code != 200:
                print("pulse: %s failed: %s" % (path, r.status_code))
                return None
            return r.json()
        except Exception:
            return None
        finally:
            try:
                r.close()
            except Exception:
                pass

    def quota_job(self):
        """The owner's credit pool: {"remaining", "limit", ...} or None. Free to call."""
        if self.fake or not self.online():
            return None
        if self.on_cellular():
            import modem
            reply = yield from self.modem.request(
                modem.GET, self.api_base, "/v1/quota", {"Authorization": "Bearer " + self._bearer()})
            if reply is None or reply[0] != 200:
                return None
            try:
                return json.loads(reply[1])
            except ValueError:
                return None
        try:
            r = requests.get(self.api_base + "/v1/quota", timeout=HTTP_TIMEOUT,
                             headers={"Authorization": "Bearer " + self._bearer()})
        except Exception as e:
            print("pulse: quota failed:", e)
            return None
        try:
            return r.json() if r.status_code == 200 else None
        except Exception:
            return None
        finally:
            try:
                r.close()
            except Exception:
                pass

    def quota(self):
        return run(self.quota_job())

    def mobile_info(self):
        """(operator, technology, band, signal dBm) once the modem is on a network, else None."""
        m = self.modem
        if m is None or not m.registered:
            return None
        return (m.operator, m.tech, m.band, m.rsrp)

    def wifi_info(self):
        """(ssid, rssi dBm, ip) of the network it's on, with None for anything unknown."""
        if not self.online():
            return (None, None, None)
        out = []
        for read in (lambda: self.wlan.config("ssid"), lambda: self.wlan.status("rssi"), lambda: self.wlan.ifconfig()[0]):
            try:
                out.append(read())
            except Exception:
                out.append(None)
        return tuple(out)

    def token_hint(self):
        # enough to tell two tokens apart, never enough to use: the prefix and last 4
        t = self._bearer() or ""
        return (t[:9] + "..." + t[-4:]) if len(t) > 16 else "none"

    def _post(self, body):
        try:
            r = requests.post(self.api_base + SCORE_PATH, json=body, timeout=HTTP_TIMEOUT,
                              headers={"Authorization": "Bearer " + self._bearer()})
        except Exception as e:                 # socket errors, DNS, TLS — all "no network"
            print("pulse: request failed:", e)
            return Result(NO_NETWORK)
        try:
            return self._classify(r)
        finally:
            try:
                r.close()
            except Exception:
                pass

    def _classify(self, r):
        code = r.status_code
        data = None
        if code == 200:
            try:
                data = r.json()
            except ValueError:
                data = None
        return self._result(code, data, self._retry_after(r) if code == 429 else None)

    def _result(self, code, data, retry_after):
        # What a status means is the same however the request travelled.
        if code == 200:
            try:
                score, ttl = int(data["score"]), int(data["ttl"])
            except (ValueError, KeyError, TypeError):
                return Result(BAD_PAYLOAD)
            try:                                 # only for a Wi-Fi scan, and not from an older server
                lat, lon = float(data["location"]["lat"]), float(data["location"]["lon"])
            except (ValueError, KeyError, TypeError):
                lat = lon = None
            if not self.state.get("paired") and not self.token:
                self.state["paired"] = True      # adopted!
                self._save()
            return Result(OK, score=score, ttl=ttl, lat=lat, lon=lon)
        if code == 401:
            if self.state.get("paired"):
                # Revoked. Keep the token: re-binding the same token is the normal
                # re-pair path server-side, and ensure_token() will rotate it once
                # it's stale. Just go back to showing the QR.
                self.state["paired"] = False
                self._save()
            return Result(UNPAIRED)
        if code == 403:
            return Result(FORBIDDEN)
        if code == 422:
            return Result(NO_LOCATION)
        if code == 429:
            return Result(THROTTLED, retry_after=retry_after)
        if code == 503:
            return Result(UNAVAILABLE)
        print("pulse: unexpected status", code)
        return Result(NO_NETWORK)

    @staticmethod
    def _retry_after(r):
        try:
            for k, v in r.headers.items():
                if k.lower() == "retry-after":
                    return int(v)
        except Exception:
            pass
        return None
