import sys, os, json, time
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import pulse, requests2, network
pulse.BACKGROUND = False            # no threads in tests: blocking work runs inline
pulse.STATE_PATH = "/tmp/state.json"
try: os.remove(pulse.STATE_PATH)
except OSError: pass

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

p = pulse.Pulse("https://api.example.test/", "airtrack://", name="AirPet")
tok = p.state["token"]
check(len(tok) == 32 and all(c in "0123456789abcdef" for c in tok), "mints a 32-hex lowercase token")
check(not p.paired, "starts unpaired")
check(p.pair_link() == "airtrack://pair/" + tok.upper() + "/AirPet", "pair link shape: " + p.pair_link())

# stable across a reload while fresh
p2 = pulse.Pulse("https://api.example.test", "airtrack://")
check(p2.state["token"] == tok, "token survives a reboot while fresh")

# stale + unpaired -> rotates; stale + paired -> never
p2.state["minted_at"] -= pulse.TOKEN_TTL_S + 1; p2._save()
p3 = pulse.Pulse("https://api.example.test", "airtrack://")
check(p3.state["token"] != tok, "stale unclaimed token is re-minted")
p3.state["paired"] = True; p3.state["minted_at"] -= pulse.TOKEN_TTL_S + 1; p3._save()
tok3 = p3.state["token"]
p4 = pulse.Pulse("https://api.example.test", "airtrack://")
check(p4.state["token"] == tok3 and p4.paired, "a paired token is never rotated")

# poll: 401 while unpaired
p4.state["paired"] = False
requests2.queue.append(requests2.Resp(401))
r = p4.poll()
check(r.status == pulse.UNPAIRED and not p4.paired, "401 -> unpaired")
url, body, headers = requests2.calls[-1]
check(url == "https://api.example.test/v1/airquality/score", "posts to the score endpoint")
check(headers["Authorization"] == "Bearer " + tok3, "bearer is the device token")
check(body["wifi"][0]["mac"] == "aa:bb:cc:dd:ee:02" and body["wifi"][0]["rssi"] == -52, "scan strongest first, hidden/empty bssid dropped: %s" % body["wifi"])
check(len(body["wifi"]) == 2 and body["client"] == "airpet", "two APs + client label")

# 200 -> paired, persisted
requests2.queue.append(requests2.Resp(200, {"score": 82, "ttl": 3600}))
r = p4.poll()
check(r.status == pulse.OK and r.score == 82 and r.ttl == 3600 and p4.paired, "200 -> OK, adopted")
check(json.load(open(pulse.STATE_PATH))["paired"] is True, "paired flag persisted")
check(r.lat is None and r.lon is None, "an older server sends no point: none is made up")
requests2.queue.append(requests2.Resp(200, {"score": 70, "ttl": 3600, "location": {"lat": 51.507, "lon": -0.128}}))
r = p4.poll()
check(r.status == pulse.OK and (r.lat, r.lon) == (51.507, -0.128), "the point the server scored comes back with the score")

# revoked later -> back to unpaired, token kept
requests2.queue.append(requests2.Resp(401))
r = p4.poll()
check(r.status == pulse.UNPAIRED and not p4.paired and p4.state["token"] == tok3, "401 after pairing -> unpaired, token kept for re-bind")

# 429 with Retry-After, 403, 503, bad payload, transport error
requests2.queue.append(requests2.Resp(429, headers={"Retry-After": "120"}))
check(p4.poll().retry_after == 120, "429 carries Retry-After")
requests2.queue.append(requests2.Resp(403)); check(p4.poll().status == pulse.FORBIDDEN, "403 -> forbidden")
requests2.queue.append(requests2.Resp(503)); check(p4.poll().status == pulse.UNAVAILABLE, "503 -> unavailable")
requests2.queue.append(requests2.Resp(200, {"nope": 1})); check(p4.poll().status == pulse.BAD_PAYLOAD, "200 without score -> bad payload")
requests2.queue.append(OSError("ECONNRESET")); check(p4.poll().status == pulse.NO_NETWORK, "socket error -> no network")

# 422 on the scan falls back to home
p5 = pulse.Pulse("https://api.example.test", "airtrack://", home=(51.5, -0.12))
requests2.queue.append(requests2.Resp(422)); requests2.queue.append(requests2.Resp(200, {"score": 40, "ttl": 1800}))
r = p5.poll()
check(r.status == pulse.OK and requests2.calls[-1][1] == {"client": "airpet", "lat": 51.5, "lon": -0.12}, "422 on scan -> retries with home")
check((r.lat, r.lon) == (51.5, -0.12) and p5.last_source == "home", "... and the sniff is placed at home, which the server doesn't echo")

# no scan, no home -> no_location without a request
network.WLAN.scan_result = []
n = len(requests2.calls)
check(p4.poll().status == pulse.NO_LOCATION and len(requests2.calls) == n, "no APs and no home -> no_location, no request")

# a token given up front
p6 = pulse.Pulse("https://api.example.test", "airtrack://", token="aapk_tst_abc")
check(p6.paired, "a baked-in token counts as paired")
network.WLAN.connected = False
check(p4.poll().status == pulse.NO_NETWORK, "offline -> no_network")

# Wi-Fi failures say why, and never raise
network.WLAN.joinable = ()          # nothing joins: each failure is the status the test sets
network.WLAN.status_code = 201
check(p4.connect("NoSuchNet", "pw", timeout_s=0) is False and p4.wifi_problem == pulse.WIFI_NOT_FOUND, "missing network -> wifi_not_found")
network.WLAN.status_code = 202
check(p4.connect("Net", "bad", timeout_s=0) is False and p4.wifi_problem == pulse.WIFI_BAD_PASSWORD, "wrong password -> wifi_bad_password")
check(p4.connect("", "", timeout_s=0) is False and p4.wifi_problem == pulse.WIFI_NOT_SET, "no ssid -> wifi_not_set")
def boom(self, s, p): raise OSError("Wifi Internal State Error")
orig = network.WLAN.connect; network.WLAN.connect = boom
check(p4.connect("Net", "pw", timeout_s=0) is False, "a connect() that raises is caught, not fatal")
network.WLAN.connect = orig
network.WLAN.connected, network.WLAN.ssid, network.WLAN.joinable = True, "Net", None
check(p4.connect("Net", "pw") is True and p4.wifi_problem is None, "already on that network -> True, problem cleared")
network.WLAN.ssid = "test-net"

# ---- over the modem instead of Wi-Fi ----
import fakemodem, modem, machine
modem.SETTLE_MS = 0
fm = fakemodem.modem; fm.reset()
network.WLAN.connected = False
network.WLAN.scan_result = [(b"a", b"\xaa\xbb\xcc\xdd\xee\x01", 1, -70, 0, False)]
c = pulse.Pulse("https://api.example.test", "airtrack://", token="aapk_tst_cell", transport=pulse.CELLULAR)
c.modem._pause = lambda ms: iter(())
check(c.modem is not None and c.on_cellular() and not c.online(), "cellular transport: a modem, not yet on a network")
check(c.poll().status == pulse.NO_NETWORK, "... so a poll says no_network without trying")
check(pulse.run(c.bring_up_job()) is True and c.online(), "bring-up registers it; now it's online without Wi-Fi")
fm.replies = [(200, '{"score":77,"ttl":3600}'), (401, '{"detail":"no"}'), (429, '{"detail":"slow down"}')]
r = c.poll()
check(r.status == pulse.OK and r.score == 77 and fm.headers["Authorization"] == "Bearer aapk_tst_cell", "a poll over mobile: score 77, token sent")
import json as _json
sent = _json.loads(fm.bodies[-1])
check(sent["wifi"][0]["mac"] == "aa:bb:cc:dd:ee:01" and sent["client"] == "airpet" and c.last_source == "wifi", "... located by a Wi-Fi scan even though Wi-Fi isn't connected")
check(c.poll().status == pulse.UNPAIRED, "401 over mobile -> unpaired")
r = c.poll()
check(r.status == pulse.THROTTLED and r.retry_after is None, "429 over mobile -> throttled (the modem can't pass on Retry-After)")
fm.replies = [(200, '{"used":45,"limit":1000,"remaining":955,"plan":"premium","resets_at":"x"}')]
check(c.quota()["remaining"] == 955 and fm.requests[-1] == ("/v1/quota", 1), "the credit balance over mobile")
check(c.sync_clock() is True and machine.RTC.last[:3] == (2026, 10, 14) and machine.RTC.last[4:7] == (14, 20, 30), "the clock is set from the network's time")
check(c.mobile_info() == ("EE", "LTE-M", "3", -101), "mobile_info for the details screen")
# no modem on the port: cellular mode falls back to Wi-Fi
modem.PROBE_TRIES, modem.PROBE_MS = 1, 20
fm.reset(); fm.alive = False
d = pulse.Pulse("https://api.example.test", "airtrack://", token="aapk_tst_fb", transport=pulse.CELLULAR)
d.modem._pause = lambda ms: iter(())
check(d.on_cellular(), "cellular mode starts out expecting the modem")
check(pulse.run(d.bring_up_job()) is False and d.modem_missing() and not d.on_cellular(), "no modem answers -> it stops expecting it")
network.WLAN.connected = True
requests2.queue.append(requests2.Resp(200, {"score": 64, "ttl": 3600}))
n = len(requests2.calls)
r = d.poll()
check(r.status == pulse.OK and r.score == 64 and len(requests2.calls) == n + 1, "... and the poll goes over Wi-Fi instead")
fm.reset(); fm.sim = False
e = pulse.Pulse("https://api.example.test", "airtrack://", token="t", transport=pulse.CELLULAR)
e.modem._pause = lambda ms: iter(())
pulse.run(e.bring_up_job())
check(e.modem_missing() and not e.on_cellular(), "no SIM is treated the same way")
fm.reset(); fm.registered = False
f = pulse.Pulse("https://api.example.test", "airtrack://", token="t", transport=pulse.CELLULAR)
f.modem._pause = lambda ms: iter(())
f.modem.register = lambda timeout_s=90: f.modem.__class__.register(f.modem, 0)
pulse.run(f.bring_up_job())
check(not f.modem_missing() and f.on_cellular(), "no signal is NOT a fallback: the modem is there and may find a network")
fm.reset(); network.WLAN.connected = False
a = pulse.Pulse("https://api.example.test", "airtrack://", token="t", transport=pulse.AUTO)
network.WLAN.connected = True
check(not a.on_cellular(), "auto: Wi-Fi carries the request when it's connected")
network.WLAN.connected = False
check(a.on_cellular(), "auto: the modem takes over when it isn't")

# ---- pretend air: no network at all ----
pulse.FAKE_DELAY_MS = 0
network.WLAN.connected = False
n_req, n_modem = len(requests2.calls), len(fm.sent)
fk = pulse.Pulse("https://api.example.test", "airtrack://", fake=True, transport=pulse.CELLULAR)
check(fk.online() and fk.paired and fk.modem is None and not fk.on_cellular(), "FAKE_AIR: online and paired with no Wi-Fi, no modem and no token")
got = [fk.poll().score for _ in range(len(pulse.FAKE_SCORES) + 2)]
check(got[:len(pulse.FAKE_SCORES)] == list(pulse.FAKE_SCORES) and got[-2:] == list(pulse.FAKE_SCORES[:2]), "... each poll returns the next score of the built-in run, round and round")
check(min(pulse.FAKE_SCORES) < 20 and max(pulse.FAKE_SCORES) >= 80 and len({s // 20 for s in pulse.FAKE_SCORES}) == 5, "... and that run visits every band")
check(len(requests2.calls) == n_req and len(fm.sent) == n_modem and fk.quota() is None and fk.sync_clock() is False, "... without a single request, by Wi-Fi or modem")
check([pulse.Pulse("x", "y", fake=42).poll().score for _ in range(2)] == [42, 42], "a number = always that score")
check([pulse.Pulse("x", "y", fake=[10, 99]).poll().score for _ in range(1)] == [10], "a list = your own run")
check(pulse.Pulse("x", "y", fake=None, token="t").fake is None and pulse.Pulse("x", "y", fake=False, token="t").fake is None, "None or False = real air")

# ---- blocking work in the background ----
def slow(): return 41 + 1
steps = 0
job = pulse.background(slow)
try:
    while True:
        next(job); steps += 1
except StopIteration as done:
    check(done.value == 42, "background(): inline when threads are off, value returned")
pulse.BACKGROUND = True
try:
    import _thread
    job = pulse.background(slow); waited = 0
    try:
        while True:
            next(job); waited += 1; time.sleep_ms(2)
    except StopIteration as done:
        check(done.value == 42, "background(): in a thread, the job yields until the value is ready (%d waits)" % waited)
    def boom(): raise OSError("radio fell over")
    try:
        pulse.run(pulse.background(boom)); check(False, "an error in the background surfaces")
    except OSError as e:
        check("radio" in str(e), "background(): an error in the thread is raised in the job, not lost")
except ImportError:
    print("ok   (no _thread on this build: background() runs inline)")
pulse.BACKGROUND = False

# ---- the forecast, for the clock ----
network.WLAN.connected = True
p = pulse.Pulse("https://api.example.test/", "airtrack://", name="AirPet")
requests2.calls = []
requests2.queue.append(requests2.Resp(200, {"location": "Testville", "timestamps": [1700000000, 1700003600], "measures": {"clean_air_score": [82.0, 61.0], "pm25": [8, 9]}}))
got = pulse.run(p.forecast_job("2026-10-06", 51.5, -0.1))
check(got == ([1700000000, 1700003600], [82.0, 61.0], "Testville"), "a forecast: the timestamps, the scores and the place: %s" % (got,))
url, body, headers = requests2.calls[-1]
check(url.endswith("/v1/airquality/forecast") and body == {"date": "2026-10-06", "timezone": "Europe/London", "latitude": 51.5, "longitude": -0.1} and headers["Authorization"].startswith("Bearer "), "... asked for with the date, the timezone and home, as the API wants")
requests2.queue.append(requests2.Resp(429, {"detail": "out of credits"}))
check(pulse.run(p.forecast_job("2026-10-06", 51.5, -0.1)) is None, "a refusal is None, not a crash")
check(pulse.run(p.forecast_job("2026-10-06", None, None)) is None and len(requests2.calls) == 2, "no home: no request")
fake = pulse.Pulse("https://api.example", "airtrack://pair/", fake=True)
ts, scores, place = pulse.run(fake.forecast_job("2026-10-06", None, None))
check(len(ts) == 24 and len(scores) == 24 and min(scores) < 60 <= max(scores) and place, "pretend air: a made-up day with a shape to it")
network.WLAN.connected = True
fake2 = pulse.Pulse("https://api.example", "airtrack://pair/", fake=True)
check(pulse.run(fake2.sync_clock_job()) is True and fake2.clock_set, "pretend air still learns the time over Wi-Fi, for the clock")
network.WLAN.connected = False
check(pulse.run(pulse.Pulse("https://api.example", "airtrack://pair/", fake=True).sync_clock_job()) is False, "... and without Wi-Fi it doesn't pretend to")

# ---- known networks: home first, the phone's hotspot when that's all there is ----
network.WLAN.connected = False
network.WLAN.scan_result = [(b"Home", b"\x01" * 6, 1, -70, 0, False), (b"Sams iPhone", b"\x02" * 6, 6, -40, 0, False), (b"Other", b"\x03" * 6, 6, -30, 0, False)]
known = [{"ssid": "Home", "password": "pw", "phone": False}, {"ssid": "Sams iPhone", "password": "x", "phone": True}]
class Joiner(pulse.Pulse):
    joined = []
    def connect(self, ssid, password, timeout_s=15):
        Joiner.joined.append(ssid); network.WLAN.connected = True; return True
j = Joiner("https://api.example", "airtrack://")
check(j.connect_any(known) and Joiner.joined == ["Home"] and not j.on_phone(), "home and the phone both in range: home wins, even though the phone is stronger")
network.WLAN.connected = False; Joiner.joined = []
network.WLAN.scan_result = [(b"Sams iPhone", b"\x02" * 6, 6, -40, 0, False)]
check(j.connect_any(known) and Joiner.joined == ["Sams iPhone"] and j.on_phone(), "only the phone in range: it borrows it")
j.drop_phone()
check(not j.on_phone() and j.network is None, "after the walk it lets go of the phone")
network.WLAN.connected = False; Joiner.joined = []
network.WLAN.scan_result = [(b"Other", b"\x03" * 6, 6, -30, 0, False)]
check(not j.connect_any(known) and j.wifi_problem == pulse.WIFI_NOT_FOUND and Joiner.joined == [], "nothing it knows in range: not found, and no attempt")
check(not j.connect_any([]) and j.wifi_problem == pulse.WIFI_NOT_SET, "no networks at all: not set")
check(j.scan_names() == ["Other"], "the names in range, for the setup page")
network.WLAN.connected = True
# already on Wi-Fi ("test-net", says the stub): that only counts for the network asked for
k = pulse.Pulse("https://api.example.test", "airtrack://")
network.WLAN.connect_calls = 0
check(k.connect("test-net", "pw") and network.WLAN.connect_calls == 0, "asked for the network it's already on: nothing to do")
k.connect("Made-up network", "pw", timeout_s=1)
check(network.WLAN.connect_calls == 1, "asked for a different one: it really tries to join it, rather than taking the one it's on (setup used to accept a made-up name)")
# a failed join stops the radio retrying: left to it, it hops channels and drags its setup network along
network.WLAN.connected, network.WLAN.joinable, network.WLAN.status_code, network.WLAN.disconnect_calls = True, (), 202, 0
k.connect("Home", "wrong", timeout_s=0, rejoin=True)
check(network.WLAN.disconnect_calls == 2, "a failed join is disconnected afterwards too, so the radio stops retrying: %d disconnects" % network.WLAN.disconnect_calls)
network.WLAN.connected, network.WLAN.joinable, network.WLAN.status_code = True, None, 1010
# its bag (the StickS3): a sniff with no network is only a scan, scored later for when it was taken
network.WLAN.scan_result = [(b"a", b"\xaa\xbb\xcc\xdd\xee\x01", 1, -70, 0, False), (b"b", b"\xaa\xbb\xcc\xdd\xee\x02", 6, -52, 0, False)]
b = pulse.Pulse("https://api.example.test", "airtrack://", token="aapk_tst_x")
before = len(requests2.calls)
aps = pulse.run(b.look_job())
check(aps and aps[0]["mac"] == "aa:bb:cc:dd:ee:02" and len(requests2.calls) == before and b.last_place, "a look: the scan and a fingerprint of the place, and nothing sent")
requests2.queue.append(requests2.Resp(200, {"score": 77, "ttl": 3600}))
r = pulse.run(b.score_job(aps, "2026-10-16T08:04:00Z"))
url, body, headers = requests2.calls[-1]
check(r.status == pulse.OK and r.score == 77 and url.endswith("/v1/airquality/score"), "scored later, by the score endpoint")
check(body["wifi"] == aps and body["time"] == "2026-10-16T08:04:00Z" and "lat" not in body, "... with the scan taken then and when, never home's coordinates: %s" % sorted(body))
requests2.queue.append(requests2.Resp(200, {"score": 60, "ttl": 3600}))
pulse.run(b.score_job(aps, None))
check("time" not in requests2.calls[-1][1], "its clock wasn't set then: no time, so it's scored for now")
before = len(requests2.calls)
check(pulse.run(b.score_job([], "2026-10-16T08:04:00Z")).status == pulse.NO_LOCATION and len(requests2.calls) == before, "no networks in view then: can't be placed, and no credit spent asking")
network.WLAN.connected = False
check(pulse.run(b.score_job(aps)).status == pulse.NO_NETWORK and len(requests2.calls) == before, "offline: not yet")
network.WLAN.connected = True
print("all pulse tests passed")
