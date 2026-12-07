# The SIM7080G client, against a scripted modem (tests/stubs/fakemodem.py).
import sys
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import fakemodem, machine, modem as M
M.SETTLE_MS = 0
fm = fakemodem.modem

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

def steps(job):
    n = 0
    try:
        while True:
            next(job); n += 1
    except StopIteration as done:
        return done.value, n

# nothing on the port
fm.reset(); fm.alive = False
m = M.Modem(); m._pause = lambda ms: iter(())          # no real waiting in tests
real_at = m._at
def quick_at(cmd, expect="OK", timeout=5000, raw=False):
    return real_at(cmd, expect, 30 if not fm.alive else timeout, raw)
m._at = quick_at
ok, n = steps(m.setup())
check(ok is False and m.problem == M.NO_MODEM, "silence on the port -> no_modem")

fm.reset(); fm.sim = False
ok, _ = steps(m.setup())
check(ok is False and m.problem == M.NO_SIM, "no SIM -> no_sim")

# a factory-fresh modem is reconfigured: LTE only, CAT-M only, UK bands, the APN
fm.reset(); fm.cmnb, fm.apn, fm.bands = 3, "YourAPN", "1,2,3,4,5,8,12,13,14,18,19,20,25,26,27,28,66,85"
ok, n = steps(m.setup())
check(ok and m.ready and fm.cmnb == 1 and fm.cnmp == 38 and fm.apn == "iot.1nce.net" and fm.bands == "3,8,20,28", "a fresh modem is set to CAT-M only, LTE only, UK bands, the APN")
check("AT+CFUN=0" in fm.sent and n >= 10, "... with the radio off while it changes, and in many small steps (it never blocks): %d" % n)
fm.sent = []
ok, _ = steps(m.setup())
check(ok and "AT+CFUN=0" not in fm.sent and not [c for c in fm.sent if c.startswith("AT+CMNB=")], "an already-configured modem is left alone")

ok, _ = steps(m.register(5))
check(ok and m.registered and (m.operator, m.tech, m.band, m.rsrp) == ("EE", "LTE-M", "3", -101), "registered roaming: operator, technology, band, signal")
fm.registered = False
m._at = lambda cmd, expect="OK", timeout=5000, raw=False: real_at(cmd, expect, timeout, raw)
import time
t = time.ticks_ms(); ok, _ = steps(M.Modem().register(0))
check(ok is False, "no network within the time allowed -> not registered")
fm.registered = True

# a request: headers, body, status and text
fm.replies = [(200, '{"score":83,"ttl":3600}'), (401, '{"detail":"Invalid bearer token"}')]
reply, n = steps(m.request(M.POST, "https://api.example.test/", "/v1/airquality/score", {"Authorization": "Bearer aapk_tst_x", "Content-Type": "application/json"}, '{"lat":51.5}'))
check(reply == (200, '{"score":83,"ttl":3600}'), "POST returns status and body: %s" % (reply,))
check(fm.headers.get("Authorization") == "Bearer aapk_tst_x" and fm.bodies[-1] == '{"lat":51.5}' and fm.requests[-1] == ("/v1/airquality/score", 3), "... having sent the token, the body and the path")
check('AT+SHCONF="URL","https://api.example.test"' in fm.sent and 'AT+CSSLCFG="sni",1,"api.example.test"' in fm.sent and fm.data, "... over TLS with the right host name, after starting mobile data")
connects = fm.sent.count("AT+SHCONN")
reply, _ = steps(m.request(M.POST, "https://api.example.test", "/v1/airquality/score", {}, "{}"))
check(reply == (401, '{"detail":"Invalid bearer token"}') and fm.sent.count("AT+SHCONN") == connects, "a failure status comes back with its body, on the connection still open")
steps(m.hang_up())
fm.connect_ok = False
reply, _ = steps(m.request(M.GET, "https://api.example.test", "/v1/quota", {}))
check(reply is None, "no connection -> None, not an exception")
fm.connect_ok = True

stamp, _ = steps(m.network_time())
check(stamp == (2026, 10, 14, 14, 20, 30), "network time is parsed: %s" % (stamp,))
print("all modem tests passed")
