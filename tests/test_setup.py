# Setup mode's deciding parts: the form, the page, the DNS trick, the settings file.
import sys, os, json
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import setup, settings, pulse, network, requests2

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

# the form
check(setup.parse_form("a=1&b=hello+world&c=%21%40") == {"a": "1", "b": "hello world", "c": "!@"}, "form fields decode, with + and %XX")
check(setup.code_from({"code": " 048213 "}) == ("048213", None) and setup.code_from({"code": "12"})[1] and setup.code_from({"code": "abcdef"})[1], "the code must be six digits")

# the wizard, one question a page
p = pulse.Pulse("https://api.example", "airtrack://")
scans = [[], ["Home", "Next door <b>"]]
portal = setup.Portal(p, [], scanner=lambda: scans.pop(0), known=["Known"])
def get(path): return portal.respond("GET %s HTTP/1.1\r\nHost: 192.168.4.1\r\n\r\n" % path)
def post(path, body): return portal.respond("POST %s HTTP/1.1\r\nContent-Length: %d\r\n\r\n%s" % (path, len(body), body))
st, body = get("/")
check(st == "200 OK" and "Which Wi-Fi is yours?" in body and 'href="/pick?ssid=Known"' in body and "Home" not in body.split("<form")[0], "step 1 lists what it knows; a scan that saw nothing isn't the end")
st, body = get("/?rescan=1")
check(body.index('ssid=Known') < body.index('ssid=Home') and 'ssid=Next%20door%20%3Cb%3E' in body and "&lt;b&gt;" in body and "<b>" not in body.split('class="pick"')[2], "'Look again' rescans: known first, names escaped in links and text")
check(get("/hotspot-detect.html")[1].count("Success") == 2 and get("/generate_204")[0] == "204 No Content" and portal.respond("GET /x HTTP/1.1\r\nHost: connectivitycheck.gstatic.com\r\n\r\n")[1].count("Success") == 2, "connectivity checks get the answer a working network gives, so no sign-in sheet appears")
st, body = get("/pick?ssid=")
check("Which Wi-Fi" in body, "picking nothing stays on step 1")
st, body = get("/pick?ssid=Home")
check("password for Home" in body and 'name="pw"' in body and "Show the password" in body, "a tapped network asks for its password, with a show-password box")
check(post("/pair", "code=048213")[0] == "302 Found" and portal.phase == "form", "a code before the Wi-Fi is in: sent back to step 1")
st, body = post("/password", "pw=secret")
check(portal.phase == "joining" and portal.pending["networks"] == [{"ssid": "Home", "password": "secret", "phone": False}] and "Joining Home" in body, "the password starts the join, and the page waits")
check("Joining Home" in get("/status")[1] and 'content="3;url=/status"' in get("/status")[1], "the wait page refreshes itself")
check(portal.respond("")[0] == "200 OK", "an empty request doesn't crash it")

# a failed join goes back to the password, not the start
network.WLAN.connected = False; network.WLAN.status_code = 202; network.WLAN.joinable = ()   # the join fails
portal._join()
check(portal.phase == "failed" and "password" in portal.why, "the wrong password: a plain reason")
st, body = get("/status")
check("That didn't work" in body and 'url="' not in body and "url=/" in body, "... the page says so and comes back by itself")
portal.retry()
st, body = get("/")
check(portal.phase == "form" and "password for Home" in body and "The password for" in body, "... to the password page, with the reason")
# a good join: the phone question, then the code
network.WLAN.connected = True; network.WLAN.joinable = None
post("/password", "pw=secret")
portal._join()
check(portal.phase == "wifi_ok" and portal.wifi["networks"][0]["password"] == "secret" and p.api_base == "https://api.example" and portal.wifi["api_base"] == "https://api.example", "joined: the Wi-Fi is worth keeping, on the servers it was already on")
check(portal.sta_url == "http://10.0.0.2/" and portal.ap is None, "... it knows its address on the home Wi-Fi and has closed its own network, so the phone goes home")
st, body = get("/")
check("Wi-Fi joined! Shall I use your phone" in body and "Maximise Compatibility" in body and 'href="/phone?skip=1"' in body, "step 2 asks about the phone, explains why, and can be skipped")
st, body = post("/phone", "ssid=")
check("Type the hotspot" in body and "phone" not in portal.draft, "an empty hotspot name is neither yes nor skip")
st, body = post("/phone", "ssid=Sams+iPhone")
check("hotspot's password" in body and portal.draft["phone"] == "Sams iPhone", "a hotspot name asks for its password")
st, body = post("/phone-password", "pw=hot")
check("pairing code" in body and "Pair a device" in body and 'name="code"' in body, "then the code page: where the code comes from, and the box")
st, body = get("/")
check("pairing code" in body, "coming back from the app lands on the code page")
st, body = post("/pair", "code=12")
check(portal.phase == "wifi_ok" and "six digits" in body, "a bad code stays put with the reason")
requests2.calls = []
requests2.queue.append(requests2.Resp(201, {"token": "aapk_tst_new"}))
st, body = post("/pair", "code=048213")
check(portal.phase == "redeeming" and "Pairing" in body, "the code starts the redeem")
while portal.phase == "redeeming": portal._redeem()
check(portal.phase == "done" and portal.result["token"] == "aapk_tst_new" and [n["ssid"] for n in portal.result["networks"]] == ["Home", "Sams iPhone"] and portal.result["networks"][1]["phone"] and p.token == "aapk_tst_new", "the code becomes a token; home and the phone are both kept")
check(requests2.calls[-1][1] == {"code": "048213", "name": "AirPet"} and "Authorization" not in (requests2.calls[-1][2] or {}), "... redeemed with the code as the only proof")
check("Paired!" in get("/status")[1] and "refresh" not in get("/status")[1], "the page says Paired! and stops refreshing")
# skipping the phone
portal = setup.Portal(p, ["Home"]); get("/pick?ssid=Home"); post("/password", "pw=x"); portal._join()
st, body = get("/phone?skip=1")
check("pairing code" in body and portal.draft["phone"] == "", "skip: straight to the code")
for code, expect in ((404, "expired"), (410, "expired"), (500, "said no")):
    portal = setup.Portal(p, ["Home"]); get("/pick?ssid=Home"); post("/password", "pw=x"); portal._join(); get("/phone?skip=1")
    requests2.queue.append(requests2.Resp(code, {"detail": "no"}))
    post("/pair", "code=111111")
    while portal.phase == "redeeming": portal._redeem()
    check(portal.phase == "failed" and expect in portal.why, "a %d from the server: %s" % (code, portal.why))
portal.retry()
check(portal.phase == "wifi_ok" and "pairing code" in get("/")[1], "... and after a bad code it's back on the code page, the Wi-Fi kept")
check(setup._quote("Sam's iPhone") == "Sam%27s%20iPhone" and setup.parse_form("ssid=Sam%27s%20iPhone")["ssid"] == "Sam's iPhone", "names survive the trip through a link")

# the JSON side: the app's device-setup protocol
import json
p = pulse.Pulse("https://api.example", "airtrack://")
portal = setup.Portal(p, ["Home", "Other"], known=["Known"]); portal.version = "abc123, 2026-10-11"
st, body = get("/api/info")
info = json.loads(body)
check(st == "200 OK" and portal.ctype == "application/json" and info == {"protocol": 1, "name": "AirPet", "model": "airtrack-companion", "firmware": "abc123, 2026-10-11", "needs": ["wifi", "hotspot"], "networks": ["Known", "Home", "Other"]}, "GET /api/info: who the device is and what it needs: %s" % info)
check(json.loads(get("/api/status")[1]) == {"status": "waiting", "name": "AirPet"}, "GET /api/status while waiting")
def api(path, data): return portal.respond("POST %s HTTP/1.1\r\nContent-Type: application/json\r\n\r\n%s" % (path, json.dumps(data)))
check(json.loads(api("/api/setup", {"networks": [], "code": "048213"})[1])["error"] == "no_network" and portal.phase == "form", "POST /api/setup needs a home network")
check(json.loads(api("/api/setup", {"networks": [{"ssid": "Home", "password": "pw"}], "code": "12"})[1])["error"] == "bad_code", "... and a six-digit code")
check(portal.respond("POST /api/setup HTTP/1.1\r\n\r\nnot json")[0] == "400 Bad Request", "... and JSON")
st, body = api("/api/setup", {"networks": [{"ssid": "Home", "password": "pw"}, {"ssid": "Phone", "password": "x", "phone": True}], "code": "048213", "environment": "staging"})
check(st == "202 Accepted" and json.loads(body) == {"status": "joining"} and portal.phase == "joining" and portal.by_app and portal.pending["code"] == "048213" and portal.pending["api_base"] == "https://api.example" and portal.pending["pair_scheme"] == "airtrack://", "a good setup starts the join with the code in hand, on the servers it is on whatever environment the app names")
check(json.loads(api("/api/setup", {"networks": [{"ssid": "Home"}], "code": "111111"})[1])["error"] == "busy", "... and a second one meanwhile is refused")
network.WLAN.connected = True
requests2.queue.append(requests2.Resp(201, {"token": "aapk_tst_app"}))
portal._join()
check(portal.phase == "redeeming" and portal.by_app and json.loads(get("/api/status")[1])["status"] == "pairing", "joined: straight on to pairing (its own network is kept up for the app: _ap_off is not called on this path)")
while portal.phase == "redeeming": portal._redeem()
check(portal.phase == "done" and portal.result["token"] == "aapk_tst_app" and [n["ssid"] for n in portal.result["networks"]] == ["Home", "Phone"], "paired, with every network the app sent")
check(json.loads(get("/api/status")[1]) == {"status": "done", "name": "AirPet"}, "GET /api/status: done")
check(portal.tick(1000) is True and portal.tick(1000 + 30000) is True, "... and it stays up for the app to read it")
check(json.loads(api("/api/done", {})[1])["status"] == "done" and portal.tick(1000 + 31000) is False, "POST /api/done: the app has it, it can go")
p3 = pulse.Pulse("https://test.example", "airtrack.test://")
portal3 = setup.Portal(p3, ["Home"]); api3 = lambda path, data: portal3.respond("POST %s HTTP/1.1\r\n\r\n%s" % (path, json.dumps(data)))
api3("/api/setup", {"networks": [{"ssid": "Home", "password": "pw"}], "code": "048213", "api_base": "https://other.example", "pair_scheme": "other://"})
check(portal3.pending["api_base"] == "https://other.example" and portal3.pending["pair_scheme"] == "other://", "the app can name the servers outright")
p3.api_base, p3.pair_scheme = "https://other.example", "other://"     # as _join leaves the link
portal3.phase = "form"
api3("/api/setup", {"networks": [{"ssid": "Home", "password": "pw"}], "code": "048213"})
check(portal3.pending["api_base"] == "https://test.example" and portal3.pending["pair_scheme"] == "airtrack.test://", "... for that attempt only: the next is back on the stick's own servers")
portal = setup.Portal(p, ["Home"]); api("/api/setup", {"networks": [{"ssid": "Home", "password": "pw"}], "code": "048213"})
portal.finished_at = None
check(portal.phase == "joining" and portal.tick(5000) is True, "a fresh setup: still going")
portal2 = setup.Portal(p, ["Home"]); api2 = lambda path, data: portal2.respond("POST %s HTTP/1.1\r\n\r\n%s" % (path, json.dumps(data)))
api2("/api/setup", {"networks": [{"ssid": "Home", "password": "wrong"}], "code": "048213"})
network.WLAN.connected = False; network.WLAN.status_code = 202; network.WLAN.joinable = ()
portal2._join()
status = json.loads(portal2.respond("GET /api/status HTTP/1.1\r\n\r\n")[1])
check(status["status"] == "failed" and status["code"] == "wifi_bad_password" and "password" in status["reason"], "a failed join tells the app why, as a code and in words: %s" % status)
network.WLAN.connected = True; network.WLAN.joinable = None
portal3 = setup.Portal(p, ["Home"]); portal3.respond("POST /api/setup HTTP/1.1\r\n\r\n" + json.dumps({"networks": [{"ssid": "Home"}], "code": "048213"}))
requests2.queue.append(requests2.Resp(404, {"detail": "no"}))
portal3._join()
while portal3.phase == "redeeming": portal3._redeem()
check(json.loads(portal3.respond("GET /api/status HTTP/1.1\r\n\r\n")[1])["code"] == "code_expired", "an expired code tells the app so")
# a network with a sign-in page answers in AirTrack's place (EE WiFi, 19 Dec 2026)
for code in (200, 302, 511):
    portal9 = setup.Portal(p, ["EE WiFi"]); portal9.respond("POST /api/setup HTTP/1.1\r\n\r\n" + json.dumps({"networks": [{"ssid": "EE WiFi"}], "code": "048213"}))
    requests2.queue.append(requests2.Resp(code))       # a page, not AirTrack's JSON
    portal9._join()
    while portal9.phase == "redeeming": portal9._redeem()
    status = json.loads(portal9.respond("GET /api/status HTTP/1.1\r\n\r\n")[1])
    check(status["code"] == "offline" and "sign-in page" in status["reason"], "a %d page that isn't AirTrack's: it can't reach AirTrack, not \"AirTrack said no\": %s" % (code, status["reason"]))
check(("config", {"pm": network.WLAN.PM_POWERSAVE}) not in network.ap_calls, "a setup join leaves power save off: its own network must stay responsive")
network.WLAN.connected = True; network.WLAN.disconnect_calls = 0
network.ap_calls[:] = []; network.sta_calls[:] = []
p.tx_power = 15
portal9.retry()
check(network.WLAN.disconnect_calls == 1 and not network.WLAN.connected and ("active", False) in network.sta_calls,
      "... and after a failure it does what a restart does: the station side off (left on EE WiFi, phones couldn't join its own)")
check(("active", True) in network.ap_calls and ("config", {"essid": "AirPet", "authmode": 0}) in network.ap_calls
      and ("config", {"txpower": 15}) in network.ap_calls and portal9.ap is not None, "... and its own network reopened if the web wizard had closed it, at the capped power")
network.ap_calls[:] = []; portal9.wifi = portal9.pending or {"ssid": "x", "password": ""}
portal9.retry()
check(("active", False) not in network.ap_calls and portal9.ap is not None, "... but an open one is left alone: restarting it threw off a phone already trying again")
p.tx_power = None
network.WLAN.connected = True
check(portal9.phase == "form" and portal9.pending is None, "set up by the app, a failure after joining goes back to the QR, not the code page nobody will fill in")
# switching the station side off drops phones on its own network, so it waits for none (20 Dec 2026)
def failed_after_joining():
    portal = setup.Portal(p, ["EE WiFi"]); portal.respond("POST /api/setup HTTP/1.1\r\n\r\n" + json.dumps({"networks": [{"ssid": "EE WiFi"}], "code": "048213"}))
    portal._ap_on()
    requests2.queue.append(requests2.Resp(302))
    portal._join()
    while portal.phase == "redeeming": portal._redeem()
    network.WLAN.connected = True; network.sta_calls[:] = []
    return portal
portal10 = failed_after_joining()
network.stations[:] = ["phone"]
portal10.tick(0)
check(portal10.phase == "failed" and portal10.wifi and ("active", False) not in network.sta_calls, "a failure past the join keeps the network while the app is still on its own, reading why")
network.stations[:] = []
portal10.tick(100)
check(portal10.wifi is None and ("active", False) in network.sta_calls and portal10.phase == "failed", "... and lets go of it as soon as the app has gone, not 20 seconds later when it may be back")
portal11 = failed_after_joining()
network.stations[:] = ["phone"]
portal11.retry()
check(("active", False) not in network.sta_calls and portal11.phase == "form" and portal11.wifi is None, "a phone already back to try again is never dropped: its own join lets go instead")
network.stations[:] = []
network.WLAN.connected = True
check(setup.setup_link("airtrack://") == "airtrack://setup/AirPet?h=1", "the QR on its screen is the app's setup deep link, saying it can use a hotspot")
check(setup.setup_link("airtrack://", ["Home", "Next door", "AirPet", "Home"]) == "airtrack://setup/AirPet?h=1&n=Home,Next%20door", "... carrying the networks it can see, its own and repeats left out")
check(setup.setup_link("airtrack://", ["n%d" % i for i in range(9)]).count(",") == 4, "... the five strongest at most")
check(len(setup.setup_link("airtrack://", ["x" * 32] * 5)) <= setup.LINK_MAX and setup.setup_link("airtrack://", ["x" * 32] * 5).count(",") < 4, "... and never longer than a QR it can show: the weakest dropped first")

# the DNS trick
q = b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07captive\x05apple\x03com\x00\x00\x01\x00\x01"
r = setup.dns_answer(q, "192.168.4.1")
check(r[:2] == b"\x12\x34" and r[2:4] == b"\x81\x80" and r[6:8] == b"\x00\x01" and r.endswith(b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04\xc0\xa8\x04\x01"), "any A question is answered with its address")
check(setup.dns_answer(q[:5], "192.168.4.1") is None and setup.dns_answer(q[:-4] + b"\x00\x1c\x00\x01", "192.168.4.1")[6:8] == b"\x00\x00", "a runt is ignored; an AAAA question gets an empty answer")

# the settings file
path = "/tmp/pompom_settings_test.json"
try: os.remove(path)
except OSError: pass
check(settings.load(path) == {"networks": [], "token": None, "api_base": None, "pair_scheme": None, "home": None}, "no file: empty settings")
settings.save({"networks": [{"ssid": "Home", "password": "pw", "phone": False}, {"ssid": "", "password": "x"}, {"ssid": "Phone", "phone": True}], "token": "t", "api_base": "https://api.x"}, path)
s = settings.load(path)
check(s["token"] == "t" and [n["ssid"] for n in s["networks"]] == ["Home", "Phone"] and s["networks"][1]["password"] == "" and s["networks"][1]["phone"], "saved and loaded, nameless entries dropped, missing fields filled")
open(path, "w").write("nonsense")
check(settings.load(path)["networks"] == [], "a spoilt file is empty settings, not a crash")
os.remove(path)
merged = settings.merge_networks([{"ssid": "A", "password": "1", "phone": False}], [{"ssid": "A", "password": "2", "phone": False}, {"ssid": "P", "password": "3", "phone": True}], [{"ssid": "B", "password": "4", "phone": False}])
check([(n["ssid"], n["password"]) for n in merged] == [("A", "1"), ("B", "4"), ("P", "3")], "merging: first source wins a clash, phones go last")
# Two cases from testing, 15 Oct 2026, both while it was already on the home Wi-Fi:
# the right network with a made-up password, and a made-up network. Both "joined".
for ssid, status_code, code in (("Home", 202, "wifi_bad_password"), ("Made-up", 201, "wifi_not_found")):
    network.WLAN.connected, network.WLAN.ssid = True, "Home"
    network.WLAN.joinable, network.WLAN.status_code = (), status_code   # the router turns the new attempt away
    portal4 = setup.Portal(p, ["Home"])
    portal4.respond("POST /api/setup HTTP/1.1\r\n\r\n" + json.dumps({"networks": [{"ssid": ssid, "password": "made-up"}], "code": "048213"}))
    portal4._join()
    status = json.loads(portal4.respond("GET /api/status HTTP/1.1\r\n\r\n")[1])
    check(status["status"] == "failed" and status["code"] == code, "already on the home Wi-Fi, %s with a made-up password: it really tries, and says %s" % (ssid, status.get("code")))
network.WLAN.connected, network.WLAN.ssid, network.WLAN.joinable, network.WLAN.status_code = True, "test-net", None, 1010
# try again after a failure: a fresh attempt, not the old one's ending (the screen and the app
# both went back to the start the moment a second attempt failed)
portal5 = setup.Portal(p, ["Home"])
portal5.phase, portal5.finished_at = "failed", 1234
portal5.respond("POST /api/setup HTTP/1.1\r\n\r\n" + json.dumps({"networks": [{"ssid": "Home", "password": "right"}], "code": "048213"}))
check(portal5.phase == "joining" and portal5.finished_at is None, "a new attempt after a failure starts afresh")
portal5.phase, portal5.finished_at = "failed", 1234
portal5.retry()
check(portal5.finished_at is None, "... and so does going back to the start")

# no clear answer from the router: one longer try, then words that claim only what it knows (19 Dec 2026)
join_s, again_s = setup.JOIN_S, setup.JOIN_AGAIN_S
setup.JOIN_S = setup.JOIN_AGAIN_S = 1                        # the real waits are 12 + 20 s
def failed_join(ssid, status_code, scan):
    network.WLAN.connected, network.WLAN.ssid = False, "test-net"
    network.WLAN.joinable, network.WLAN.status_code, network.WLAN.scan_result = (), status_code, scan
    network.WLAN.connect_calls = 0
    portal6 = setup.Portal(p, [ssid])
    portal6.respond("POST /api/setup HTTP/1.1\r\n\r\n" + json.dumps({"networks": [{"ssid": ssid, "password": "pw"}], "code": "048213"}))
    portal6._join()
    return portal6, json.loads(portal6.respond("GET /api/status HTTP/1.1\r\n\r\n")[1])
scan = network.WLAN.scan_result
portal6, status = failed_join("17CR", 204, [(b"17CR", b"\x01", 6, -85, 3, False), (b"17CR", b"\x02", 6, -64, 3, False)])
check(network.WLAN.connect_calls == 2 and status["detail"] == {"status": 204, "tries": 2, "seen": True, "rssi": -64, "channel": 6, "auth": 3},
      "a timeout gets a second, longer try, and the app hears what the radio and a scan found (strongest copy): %s" % status.get("detail"))
check(status["code"] == "wifi_timeout" and "password" not in status["reason"] and "isn't answering" in status["reason"] and "nearer the router" in status["reason"],
      "... and the words don't blame the password, which it doesn't know: %s" % status["reason"])
check("17CR" not in json.dumps(status["detail"]), "... and the detail carries no network name")
_, status = failed_join("17CR", 204, [(b"17CR", b"\x01", 11, -86, 3, False)])
check("weak" in status["reason"] and status["detail"]["rssi"] == -86, "a faint network: it says the signal is weak, which it measured: %s" % status["reason"])
_, status = failed_join("Work", 204, [(b"Work", b"\x01", 1, -50, 5, False)])
check("username" in status["reason"], "an enterprise network: it says it needs a username: %s" % status["reason"])
_, status = failed_join("17CR", 204, [])
check(status["detail"] == {"status": 204, "tries": 2, "seen": False}, "gone from a scan after: it says so: %s" % status["detail"])
_, status = failed_join("17CR", 202, scan)
check(network.WLAN.connect_calls == 1 and status["code"] == "wifi_bad_password", "a clear answer (wrong password) isn't tried again")
_, status = failed_join("EE WiFi", 210, [(b"EE WiFi", b"\x01", 1, -71, 0, False)])
check(network.WLAN.connect_calls == 1 and status["code"] == "wifi_security" and "open network" in status["reason"],
      "no network with security it can match (210) is a clear answer too, and an open one given a password says so: %s" % status["reason"])
_, status = failed_join("Odd", 211, [(b"Odd", b"\x01", 1, -60, 8, False)])
check(status["code"] == "wifi_security" and "kind of security" in status["reason"], "... and any other mismatch: %s" % status["reason"])
# the failure is timed from after the join, which blocked: else it was gone before the app could read it
portal8, _ = failed_join("17CR", 204, [])
portal8.phase, portal8.finished_at, portal8._join_shown = "joining", None, True
portal8.tick(1000)
check(portal8.phase == "failed" and portal8.finished_at is None, "the tick a join ran in doesn't start the failure's clock: its `now` is from before the join")
portal8.tick(40000)
check(portal8.finished_at == 40000, "... the next tick does")
setup.JOIN_S, setup.JOIN_AGAIN_S = join_s, again_s
network.WLAN.connected, network.WLAN.ssid, network.WLAN.joinable, network.WLAN.status_code, network.WLAN.scan_result = True, "test-net", None, 1010, scan

# resting its own network, and waking it
portal7 = setup.Portal(p, ["Home"]); portal7.open()
check(portal7.tick(5000) and portal7.last_request is None, "no phone has asked anything yet")
portal7.rest()
check(portal7.resting and portal7.ap is None, "resting: its network is closed")
network.ap_calls = []
portal7.wake(9000)
check(not portal7.resting and portal7.ap is not None and ("config", {"essid": "AirPet", "authmode": 0}) in network.ap_calls and portal7.last_request == 9000,
      "woken: its network is back, and the wait before it can rest starts again")
portal7.close()
print("all setup tests passed")
