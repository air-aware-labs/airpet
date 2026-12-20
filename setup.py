# setup.py — getting set up without a laptop
#
# With nothing configured it opens its own Wi-Fi network, "AirPet", and shows a QR a
# phone can scan to join it. The phone's "sign in to network" sheet (or 192.168.4.1)
# opens a one-page form: home Wi-Fi (picked from what it can see) and its password, the
# phone's hotspot (optional), and a six-digit pairing code from the AirTrack app. It
# joins the Wi-Fi, redeems the code itself (the code is the proof: no token is ever
# typed or shown), saves the lot to its flash, and is itself. A parent never sees a file.
#
# The web side is tiny and plain: an HTTP/1.0 responder polled from the main loop, and a
# DNS responder that answers every name with its address, which is what makes phones pop
# the sign-in sheet. Both run only while setup is open. Everything that decides is a pure
# function here (request in, response out), so it all runs under the tests.
import json
import network
import os
import socket
import time

AP_NAME  = "AirPet"
AP_IP    = "192.168.4.1"
PAGE_URL = "http://%s/" % AP_IP                      # the web wizard, for a phone already on its network (no app)
EASY_URL = "http://airtrack"                      # what the screens tell people: in setup mode it answers every
                                                    # name with its own address, and this one is easy to type
PROTOCOL = 1                                         # the AirTrack device setup protocol (notes/device-setup-protocol.md)
MODEL    = "airtrack-companion"
DONE_CLOSE_S = 90                                    # after a setup through the app, how long its network stays up for the app to read the result

LINK_NETWORKS = 5                                    # the strongest networks it can see go in the link, so the app
LINK_MAX = 220                                       # can offer them before joining it; capped to keep the QR scannable

def setup_link(scheme, networks=()):
    """The deep link on its screen: scanned with the phone's camera it opens the AirTrack
    app on its device-setup screen, which joins its network and does the rest. The
    networks it can see ride along (?n=a,b,c) so the app can offer a list straight away."""
    link = "%ssetup/%s?h=1" % (scheme, _quote(AP_NAME))   # h=1: it can use a phone's hotspot, so the app asks about one
    names = []
    for n in networks:
        if n and n != AP_NAME and n not in names:
            names.append(n)
        if len(names) >= LINK_NETWORKS:
            break
    while names:
        tail = "&n=" + ",".join(_quote(n) for n in names)
        if len(link) + len(tail) <= LINK_MAX:
            return link + tail
        names.pop()                                     # too long for a QR it can show: drop the weakest
    return link
HOSTNAME = "airpet"                                  # airpet.local, where the firmware advertises it
JOIN_S   = 12                                           # seconds it gives a home network to answer
JOIN_AGAIN_S = 20                                       # ... and once more, longer, when the first try got no clear answer
AGAIN_PATH = "/flash/pompom_setup_again"                 # there, setup opens again after a restart (see Portal._restart)
WEAK_DBM = -80                                          # a network this faint or fainter is too weak to rely on
AUTH_OPEN = 0                                           # the scan's security code for an open network
AUTH_ENTERPRISE = 5                                     # the scan's security code for WPA2-Enterprise: a username as well, which setup can't ask for


def failure_words(code, ssid, seen, name="AirPet", password=""):
    """What to say when the home Wi-Fi wouldn't have it. Says only what it knows: a timeout
    is not called a wrong password, though one can look like that."""
    if code == "wifi_not_found":
        # name the network: a misspelt name is the commonest reason it can't find it
        return "Can't find a Wi-Fi network called \"%s\". Check the spelling: capitals count." % ssid
    if code == "wifi_bad_password":
        return "The password for \"%s\" doesn't work." % ssid
    if seen and seen.get("auth") == AUTH_OPEN and password:
        return "\"%s\" is an open network with no password. Leave the password empty and try again." % ssid
    if code == "wifi_security":
        return "\"%s\" uses a kind of security %s can't join." % (ssid, name)
    if seen and seen.get("auth") == AUTH_ENTERPRISE:
        return "\"%s\" needs a username as well as a password, which %s can't use." % (ssid, name)
    if seen and seen.get("rssi") is not None and seen["rssi"] <= WEAK_DBM:
        return "The signal from \"%s\" is weak here. Move %s nearer the router and try again." % (ssid, name)
    return "\"%s\" isn't answering. Move %s nearer the router and try again." % (ssid, name)

HEAD = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Set up AirPet</title><style>
body{font-family:-apple-system,Helvetica,Arial,sans-serif;margin:0;background:#F4F8FD;color:#1A1A1A}
main{max-width:28rem;margin:0 auto;padding:1.25rem 1.25rem 3rem}h1{font-size:1.55rem;margin:.6rem 0 .5rem;line-height:1.2}p{margin:.3rem 0 1rem;color:#4A5E72;line-height:1.4}
.steps{font-size:.85rem;color:#4A5E72;letter-spacing:.04em}
.pick{display:block;width:100%%;box-sizing:border-box;text-align:left;font-size:1.1rem;font-weight:600;padding:1rem 1.1rem;margin:.5rem 0;border:2px solid #DBE6F0;border-radius:.9rem;background:#fff;color:#1A1A1A;text-decoration:none}
.pick.quiet{font-weight:400;color:#4A5E72}
input{width:100%%;box-sizing:border-box;font-size:1.25rem;padding:.85rem .9rem;border:2px solid #DBE6F0;border-radius:.9rem;background:#fff;margin-top:.6rem}
.code{letter-spacing:.35em;font-size:1.8rem;text-align:center}
button{width:100%%;margin-top:1.1rem;font-size:1.15rem;font-weight:700;padding:1rem;border:0;border-radius:999px;background:#FF610A;color:#fff}
.skip{display:block;text-align:center;margin-top:1rem;color:#4A5E72}
ol{padding-left:1.2rem;color:#1A1A1A;line-height:1.5}label.show{display:flex;gap:.5rem;align-items:center;margin-top:.6rem;color:#4A5E72;font-size:.95rem}label.show input{width:auto;margin:0}
.err{color:#E1244D;font-weight:600}small{display:block;color:#4A5E72;margin-top:.5rem;line-height:1.4}
</style></head><body><main>"""
FOOT = """</main></body></html>"""
SHOW_PW = """<label class="show"><input type="checkbox" onclick="document.getElementById('pw').type=this.checked?'text':'password'"> Show the password</label>"""

WAIT = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="3;url=/status">
<title>AirPet</title><style>body{font-family:-apple-system,Helvetica,Arial,sans-serif;background:#F4F8FD;color:#1A1A1A;text-align:center;padding:3rem 1.25rem}h1{font-size:1.5rem}p{color:#4A5E72}</style></head>
<body><h1>%(title)s</h1><p>%(line)s</p></body></html>"""

def _unquote(s):
    out, i = [], 0
    s = s.replace("+", " ")
    while i < len(s):
        if s[i] == "%" and i + 2 < len(s):
            try:
                out.append(chr(int(s[i + 1:i + 3], 16)))
                i += 3
                continue
            except ValueError:
                pass
        out.append(s[i])
        i += 1
    return "".join(out)

def parse_form(body):
    """application/x-www-form-urlencoded -> dict (last value wins)."""
    form = {}
    for pair in body.split("&"):
        if "=" in pair:
            k, v = pair.split("=", 1)
            form[_unquote(k)] = _unquote(v)
    return form

def _quote(s):
    out = []
    for ch in str(s):
        if ch.isalpha() or ch.isdigit() or ch in "-_.":
            out.append(ch)
        else:
            out.append("".join("%%%02X" % b for b in ch.encode("utf-8")))
    return "".join(out)

def _note(note):
    return ('<p class="err">%s</p>' % _escape(note)) if note else ""

def _escape(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

def code_from(form):
    code = (form.get("code") or "").strip()
    if len(code) == 6 and code.isdigit():
        return code, None
    return None, "The pairing code is six digits."


class Portal:
    """Setup mode: its own network, the page, and the steps after Save. Call tick()
    from the main loop; it never blocks for more than a few milliseconds."""
    def __init__(self, link, ssids=(), name="AirPet", scanner=None, known=()):
        self.link = link
        self.servers = (link.api_base, link.pair_scheme)   # the stick's own, kept: _join points the link at what an attempt asked for
        self._join_shown = False     # the screen has had its tick to say "Joining..."
        self.ssids = list(ssids)      # networks it can see, for the form's list
        self.scanner = scanner        # looks again when the list is empty, or asked to
        self.known = list(known)      # networks it already knows: always listed first
        self.name = name
        self.phase = "form"           # form -> joining -> wifi_ok -> redeeming -> done | failed
        self.wifi = None              # the Wi-Fi settings, once joined (saved by the caller)
        self.draft = {}               # the wizard's answers so far
        self.sta_url = None           # its address on the home network once joined: the wizard carries on there
        self.by_app = False           # set up through the app's JSON API: its network stays up until the app has read the result
        self.ctype = "text/html; charset=utf-8"
        self.version = ""             # the firmware version, for /api/info
        self.why = ""                 # what went wrong, for the page and the screen
        self.fail_code = None         # ... and as a code for the app: wifi_not_found, wifi_bad_password, wifi_timeout, code_expired, offline, refused
        self.fail_detail = None       # ... and what the radio and a scan said, for the logs and the app (no names)
        self.tries = 0                # join attempts in the last try
        self.resting = False          # its own network closed to save the battery until a button wakes it
        self.restart = False          # asks the body to restart into setup: see _restart
        self.last_request = None      # when a phone last asked it anything, on the loop's clock
        self.release = False          # the app has said it's done
        self.pending = None           # the settings being tried
        self.result = None            # the settings to keep, once it all worked
        self.ap = None
        self.http = None
        self.dns = None
        self.job = None               # the redeem job in flight
        self.finished_at = None

    # ---- the network side ----
    def open(self):
        try:
            network.hostname(HOSTNAME)            # airpet.local, if this build does mDNS
        except Exception:
            pass
        self._ap_on()
        self.http = self._listen(socket.SOCK_STREAM, 80)
        self.dns = self._listen(socket.SOCK_DGRAM, 53)

    def rest(self):
        """Close its own network while nobody is using it: it costs more battery than anything
        else in setup. The listeners stay, so wake() is all it takes to carry on."""
        if self.ap is not None:
            self._ap_off()
            self.resting = True

    def wake(self, now):
        if self.resting:
            self.resting = False
            self._ap_on()
            self.last_request = now   # a fresh wait before it can rest again

    def _ap_on(self):
        try:
            self.ap = network.WLAN(network.AP_IF)
            self.ap.active(True)
            self.ap.config(essid=AP_NAME, authmode=0)        # open: it lives a minute and carries no secret of its own
            if self.link.tx_power is not None:
                try:
                    self.ap.config(txpower=self.link.tx_power)   # the body's cap: full power browned it out
                except Exception as e:
                    print("setup: couldn't cap the power:", e)
            try:
                self.ap.ifconfig((AP_IP, "255.255.255.0", AP_IP, AP_IP))
            except Exception:
                pass
        except Exception as e:
            print("setup: no access point:", e)
            self.ap = None

    def _listen(self, kind, port):
        try:
            s = socket.socket(socket.AF_INET, kind)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", port))
            if kind == socket.SOCK_STREAM:
                s.listen(2)
            s.setblocking(False)
            return s
        except Exception as e:
            print("setup: can't listen on", port, e)
            return None

    def joined(self):
        """How many phones are on its network right now (0 if the build can't say)."""
        if self.ap is None:
            return 0
        try:
            return len(self.ap.status("stations"))
        except Exception:
            return 0

    def _ap_off(self):
        if self.ap is not None:
            try:
                self.ap.active(False)
            except Exception:
                pass
            self.ap = None

    def close(self):
        for s in (self.http, self.dns):
            try:
                if s is not None:
                    s.close()
            except Exception:
                pass
        self.http = self.dns = None
        if self.ap is not None:
            try:
                self.ap.active(False)
            except Exception:
                pass
            self.ap = None

    def tick(self, now):
        """One turn: answer a DNS question, serve a request, step the join or the
        redeem. Returns True while setup is still going."""
        self._serve_dns()
        if self._serve_http():
            self.last_request = now
        blocked = False
        if self.phase == "joining":
            # the join blocks for seconds: give the screen one tick to say "Joining..." first
            if self._join_shown:
                self._join_shown = False
                self._join()
                blocked = True
            else:
                self._join_shown = True
        elif self.phase == "redeeming":
            self._redeem()
        # after a join, `now` is up to a minute old: the end is timed from the next tick, or the
        # failure was gone before the app could read it (19 Dec 2026)
        if self.phase in ("done", "failed") and self.finished_at is None and not blocked:
            self.finished_at = now
        if self.phase == "failed" and self.by_app and self.wifi and self.joined() == 0:
            self._restart()       # the app has read the failure and gone
        if self.phase == "done" and self.by_app and not self.release:
            try:
                import time as _t
                if _t.ticks_diff(now, self.finished_at) < DONE_CLOSE_S * 1000:
                    return True           # paired, but the app hasn't read the result yet: stay
            except Exception:
                pass
        return self.phase != "done"

    def _serve_dns(self):
        if self.dns is None:
            return
        try:
            data, addr = self.dns.recvfrom(512)
        except OSError:
            return
        reply = dns_answer(data, AP_IP)
        if reply:
            try:
                self.dns.sendto(reply, addr)
            except OSError:
                pass

    def _serve_http(self):
        """Answer one waiting request, if there is one. True if a phone asked anything."""
        if self.http is None:
            return False
        try:
            conn, _ = self.http.accept()
        except OSError:
            return False
        try:
            conn.settimeout(1.5)
            raw = conn.recv(2048)
            try:
                raw += conn.recv(2048) if b"\r\n\r\n" in raw and _needs_more(raw) else b""
            except OSError:
                pass
            status, body = self.respond(raw.decode("utf-8", "ignore") if raw else "")
            head = "HTTP/1.0 %s\r\nContent-Type: %s\r\nConnection: close\r\n" % (status, self.ctype)
            if status.startswith("302"):
                head += "Location: http://%s/\r\n" % AP_IP
            payload = body.encode("utf-8")       # the length is in bytes: a non-ASCII network name is longer than it looks
            conn.send((head + "Content-Length: %d\r\n\r\n" % len(payload)).encode() + payload)
        except Exception as e:
            print("setup: request failed:", e)
        finally:
            try:
                conn.close()
            except Exception:
                pass
        return True

    # ---- the deciding part: a request in, (status, html) out ----
    # A wizard, one question a page: which Wi-Fi, its password, (joins), the phone's
    # hotspot or not, its name, its password, then the pairing code. The answers so far
    # live in self.draft until they're tried.
    def respond(self, request):
        line = request.split("\r\n", 1)[0] if request else ""
        parts = line.split(" ")
        method, path = (parts[0], parts[1]) if len(parts) >= 2 else ("GET", "/")
        path, _, query = path.partition("?")
        body = request.split("\r\n\r\n", 1)[1] if "\r\n\r\n" in request else ""
        form = parse_form(body if method == "POST" else query)
        self.ctype = "text/html; charset=utf-8"
        if path.startswith("/api/"):
            return self.api(method, path, body)
        # Phones check for internet the moment they join. Answer as a working network does,
        # so no "sign in" sheet appears: two browsers on one form was chaos. (A sheet can't
        # switch to the AirTrack app for the code, either.)
        if path in ("/generate_204", "/gen_204") or path.endswith("/generate_204"):
            return "204 No Content", ""
        if path in ("/hotspot-detect.html", "/library/test/success.html", "/success.txt") or "captive.apple.com" in request.split("\r\n\r\n")[0] or "connectivitycheck" in request.split("\r\n\r\n")[0] or "msftconnecttest" in request.split("\r\n\r\n")[0]:
            return "200 OK", "<HTML><HEAD><TITLE>Success</TITLE></HEAD><BODY>Success</BODY></HTML>"
        if path == "/status":
            return "200 OK", self.wait_page()
        if path == "/pick":                                  # a network was tapped, or typed
            ssid = (form.get("ssid") or "").strip()
            if not ssid:
                return "200 OK", self.pick_page()
            self.draft["home"] = ssid
            return "200 OK", self.password_page()
        if path == "/password" and method == "POST":
            if not self.draft.get("home"):
                return "200 OK", self.pick_page()
            self.draft["home_pw"] = form.get("pw") or ""
            if self.phase in ("joining", "redeeming"):
                return "200 OK", self.wait_page()
            self.pending = {"networks": [{"ssid": self.draft["home"], "password": self.draft["home_pw"], "phone": False}],
                            "api_base": self.servers[0], "pair_scheme": self.servers[1]}
            self.why, self.phase, self.finished_at = "", "joining", None
            return "200 OK", self.wait_page()
        if self.phase == "form":
            if path != "/":
                return "302 Found", ""
            if self.why and self.draft.get("home") and "rescan" not in form:
                return "200 OK", self.password_page(note=self.why)   # back from a failed join: try the password again
            return "200 OK", self.pick_page(rescan="rescan" in form)
        if self.phase in ("joining", "redeeming", "done", "failed"):
            return ("200 OK", self.wait_page()) if path == "/" else ("302 Found", "")
        # wifi_ok: the phone, then the code
        if path == "/phone":
            if form.get("skip"):
                self.draft["phone"] = ""
                return "200 OK", self.code_page()
            if method == "POST":
                name = (form.get("ssid") or "").strip()
                if not name:
                    return "200 OK", self.phone_page(note="Type the hotspot's name, or skip.")
                self.draft["phone"] = name
                return "200 OK", self.phone_password_page()
            return "200 OK", self.phone_page()
        if path == "/phone-password" and method == "POST":
            self.draft["phone_pw"] = form.get("pw") or ""
            return "200 OK", self.code_page()
        if path == "/pair" and method == "POST":
            code, why = code_from(form)
            if code is None:
                return "200 OK", self.code_page(note=why)
            networks = list(self.wifi["networks"])
            if self.draft.get("phone"):
                networks.append({"ssid": self.draft["phone"], "password": self.draft.get("phone_pw", ""), "phone": True})
            self.pending = dict(self.wifi, networks=networks, code=code)
            self.wifi = dict(self.pending)
            self.why, self.phase = "", "redeeming"
            self.job = self.link.redeem_job(code, self.name)
            return "200 OK", self.wait_page()
        if path == "/":
            return "200 OK", (self.code_page() if "phone" in self.draft else self.phone_page())
        return "302 Found", ""

    # ---- the JSON side: the AirTrack app's device-setup protocol ----
    def api(self, method, path, body):
        self.ctype = "application/json"
        def reply(status, data):
            return status, json.dumps(data)
        if path == "/api/info" and method == "GET":
            return reply("200 OK", {"protocol": PROTOCOL, "name": self.name, "model": MODEL, "firmware": self.version,
                                    "needs": ["wifi", "hotspot"], "networks": self._networks()})
        if path == "/api/status" and method == "GET":
            status = {"form": "waiting", "joining": "joining", "wifi_ok": "joined", "redeeming": "pairing",
                      "done": "done", "failed": "failed"}.get(self.phase, self.phase)
            data = {"status": status, "name": self.name}
            if self.phase == "failed":
                data["reason"] = self.why
                data["code"] = self.fail_code
                if self.fail_detail:
                    data["detail"] = self.fail_detail
            return reply("200 OK", data)
        if path == "/api/setup" and method == "POST":
            try:
                want = json.loads(body) if body else {}
            except ValueError:
                return reply("400 Bad Request", {"error": "bad_json"})
            if self.phase in ("joining", "redeeming"):
                return reply("409 Conflict", {"error": "busy"})
            networks = []
            for n in want.get("networks") or ():
                try:
                    ssid = str(n.get("ssid") or "").strip()
                except AttributeError:
                    ssid = ""
                if ssid:
                    networks.append({"ssid": ssid, "password": str(n.get("password") or ""), "phone": bool(n.get("phone"))})
            if not networks or networks[0]["phone"]:
                return reply("400 Bad Request", {"error": "no_network", "message": "A home Wi-Fi network is needed first."})
            code = str(want.get("code") or "").strip()
            if not (len(code) == 6 and code.isdigit()):
                return reply("400 Bad Request", {"error": "bad_code", "message": "The pairing code is six digits."})
            # the servers it is already on (config.py's API_BASE, else what setup saved, else the real
            # ones), not the app's "environment": a stick only knows the real servers by name
            api_base, scheme = self.servers
            self.pending = {"networks": networks, "code": code, "api_base": str(want.get("api_base") or api_base), "pair_scheme": str(want.get("pair_scheme") or scheme)}
            self.draft = {"home": networks[0]["ssid"], "phone": ""}
            self.by_app, self.why, self.fail_code, self.phase = True, "", None, "joining"
            self.finished_at = None           # a fresh attempt: the last one's end no longer counts
            return reply("202 Accepted", {"status": "joining"})
        if path == "/api/done" and method == "POST":
            self.release = True           # the app has read the result: its network can go
            return reply("200 OK", {"status": self.phase})
        return reply("404 Not Found", {"error": "unknown"})

    def _networks(self, rescan=False):
        if self.scanner and (rescan or not self.ssids):
            try:
                self.ssids = list(self.scanner())
            except Exception as e:
                print("setup: scan failed:", e)
        names = []
        for n in self.known + self.ssids:
            if n and n not in names:
                names.append(n)
        return names

    def pick_page(self, rescan=False):
        picks = "".join('<a class="pick" href="/pick?ssid=%s">%s</a>' % (_quote(n), _escape(n)) for n in self._networks(rescan))
        return HEAD + """<div class="steps">STEP 1 OF 4</div><h1>Hello! Which Wi-Fi is yours?</h1><p>Tap your home network.</p>%s
<form method="get" action="/pick"><input name="ssid" placeholder="Or type a network's name"><button type="submit">Next</button></form>
<a class="skip" href="/?rescan=1">Not there? Look again</a>
<small>I only speak 2.4&nbsp;GHz Wi-Fi.</small>%s""" % (picks, FOOT)

    def password_page(self, note=""):
        return HEAD + """<div class="steps">STEP 1 OF 4</div><h1>What's the password for %s?</h1>
<form method="post" action="/password"><input id="pw" name="pw" type="password" autocomplete="off" autofocus>%s<button type="submit">Join</button></form>
<a class="skip" href="/">Different network</a>%s""" % (_escape(self.draft.get("home", "")), SHOW_PW, _note(note) + FOOT)

    def phone_page(self, note=""):
        return HEAD + """<div class="steps">STEP 2 OF 4</div><h1>Wi-Fi joined! Shall I use your phone's hotspot on walks?</h1>
<p>From here on I'm on your home Wi-Fi, and so is your phone, so you can pop over to the AirTrack app whenever you like.</p>
<p>Out of range of home Wi-Fi, I'd borrow your phone's internet to sniff the air. You'd switch the hotspot on before a walk.</p>
<form method="post" action="/phone"><input name="ssid" placeholder="The hotspot's name, exactly as the phone shows it" autofocus>%s<button type="submit">Yes, use it</button></form>
<a class="skip" href="/phone?skip=1">Skip for now</a>
<small>Phones hide 2.4&nbsp;GHz hotspots by default. On iPhone, switch on "Maximise Compatibility" in Personal Hotspot.</small>%s""" % (_note(note), FOOT)

    def phone_password_page(self):
        return HEAD + """<div class="steps">STEP 3 OF 4</div><h1>And the hotspot's password?</h1>
<form method="post" action="/phone-password"><input id="pw" name="pw" type="password" autocomplete="off" autofocus>%s<button type="submit">Next</button></form>
<a class="skip" href="/phone">Back</a>%s""" % (SHOW_PW, FOOT)

    def code_page(self, note=""):
        return HEAD + """<div class="steps">STEP 4 OF 4</div><h1>Last thing: a pairing code</h1>
<ol><li>Open the AirTrack app.</li><li>Settings, then Connections, then <b>Pair a device</b>.</li><li>Come back and type the six digits. They last a minute.</li></ol>
<form method="post" action="/pair"><input id="code" name="code" class="code" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" placeholder="000000" autofocus><button type="submit">Pair</button></form>
<small>If this page disappears, open <b>http://airtrack</b> (or 192.168.4.1) in the browser while on my "AirPet" network, or tap my screen to bring it back.</small>%s""" % (_note(note) + FOOT)

    def wait_page(self):
        if self.phase == "joining":
            return WAIT % {"title": "Joining %s..." % _escape(self.pending["networks"][0]["ssid"]), "line": "Up to a minute."}
        if self.phase == "wifi_ok":
            return self.code_page() if "phone" in self.draft else self.phone_page()
        if self.phase == "redeeming":
            return WAIT % {"title": "Pairing...", "line": "Checking the code with AirTrack."}
        if self.phase == "done":
            return WAIT.replace('<meta http-equiv="refresh" content="3;url=/status">', "") % {"title": "Paired!", "line": "Your AirPet is ready. You can leave this page; its Wi-Fi network closes by itself."}
        if self.phase == "failed":
            return WAIT.replace('<meta http-equiv="refresh" content="3;url=/status">', '<meta http-equiv="refresh" content="5;url=/">') % {"title": "That didn't work", "line": _escape(self.why) + " Back in a moment."}
        return WAIT % {"title": "AirPet", "line": ""}

    # ---- after Save ----
    def _join(self):
        # joining blocks for up to JOIN_S + JOIN_AGAIN_S: the page says so, and nothing else is happening
        home = self.pending["networks"][0]
        self.fail_detail = None
        joined = self.link.connect(home["ssid"], home["password"], timeout_s=JOIN_S, rejoin=True, power_save=False)   # afresh: a wrong password must show
        self.tries = 1
        if not joined and self.link.wifi_problem not in ("wifi_not_found", "wifi_bad_password", "wifi_security"):
            # no clear answer: some routers (mesh, slow DHCP) need longer, so give it one more go
            self.tries = 2
            joined = self.link.connect(home["ssid"], home["password"], timeout_s=JOIN_AGAIN_S, rejoin=True, power_save=False)
        if joined:
            self.link.api_base = self.pending["api_base"].rstrip("/")
            self.link.pair_scheme = self.pending["pair_scheme"]
            self.wifi = dict(self.pending)        # worth keeping even if the pairing is abandoned
            try:
                ip = self.link.wifi_info()[2]
                self.sta_url = ("http://%s/" % ip) if ip else None
            except Exception:
                self.sta_url = None
            if self.by_app:
                # the app gave the code with the Wi-Fi: straight on, and its network stays
                # up so the app can read how it went
                self.job = self.link.redeem_job(self.pending["code"], self.name)
                self.phase = "redeeming"
                return
            # Close its own network: with it gone the phone goes back to the home Wi-Fi by
            # itself (told it had internet, it would stay put), and the wizard carries on
            # at its address there. The page and DNS listeners stay up for that.
            self._ap_off()
            self.phase = "wifi_ok"
        else:
            self.fail_code = self.link.wifi_problem or "wifi_timeout"
            seen = self.link.look_for(home["ssid"])
            self.fail_detail = {"status": self.link.wifi_status, "tries": self.tries, "seen": seen is not None}
            if seen:
                self.fail_detail.update(seen)
            self.why = failure_words(self.fail_code, home["ssid"], seen, self.name, home["password"])
            self.phase = "failed"

    def _redeem(self):
        try:
            next(self.job)
            return
        except StopIteration as done:
            status, token = done.value if done.value else ("failed", None)
        except Exception as e:
            print("setup: redeem failed:", e)
            status, token = "failed", None
        self.job = None
        if status == "ok":
            self.result = {"networks": self.pending["networks"], "token": token,
                           "api_base": self.pending["api_base"], "pair_scheme": self.pending["pair_scheme"]}
            self.phase = "done"
        else:
            self.fail_code = {"expired": "code_expired", "offline": "offline"}.get(status, "refused")
            self.why = {"expired": "That code has expired or been used. Get a fresh one from the app.",
                        "offline": "Joined the Wi-Fi, but can't reach AirTrack from it. Networks with a sign-in page won't work."}.get(status, "AirTrack said no to that code.")
            self.phase = "failed"

    def retry(self):
        """After a failure: back to the code page if the Wi-Fi is in, else to the form
        (the page does this by itself too). Set up by the app, always the form: the app has
        gone, and nothing would ever bring the code page a code."""
        self.job, self.finished_at = None, None
        if self.wifi and self.link.online() and not self.by_app:
            self.phase = "wifi_ok"
            return
        if self.wifi:
            self._restart()       # a phone still on its network can't be answered anyway
        self.wifi = None
        self.phase, self.pending = "form", None

    def _restart(self):
        """A failure after joining a network: ask for a restart into setup. On EE WiFi something
        in the firmware took all ten sockets within seconds and kept them after it left, so its
        own network could answer no phone and every request failed (errno 23); only a restart
        frees them (20 Dec 2026)."""
        self.restart = True

    def kick(self):
        """Bring the phone's sign-in sheet back: drop the network for a moment so phones
        rejoin and run their connectivity check again."""
        if self.ap is None:
            return
        try:
            self.ap.active(False)
            time.sleep_ms(600)
            self.ap.active(True)
            self.ap.config(essid=AP_NAME, authmode=0)
        except Exception as e:
            print("setup: couldn't restart the network:", e)


def _needs_more(raw):
    head, _, body = raw.partition(b"\r\n\r\n")
    for line in head.split(b"\r\n"):
        if line.lower().startswith(b"content-length:"):
            try:
                return len(body) < int(line.split(b":", 1)[1].strip())
            except ValueError:
                return False
    return False

def dns_answer(query, ip):
    """Answer any A question with ip: the one trick that makes a phone open the sign-in
    sheet. Returns the reply packet, or None for anything that isn't a plain question."""
    if len(query) < 12:
        return None
    qdcount = (query[4] << 8) | query[5]
    if qdcount != 1:
        return None
    i = 12
    while i < len(query) and query[i] != 0:        # skip the name's labels
        i += query[i] + 1
    i += 1
    if i + 4 > len(query):
        return None
    qtype = (query[i] << 8) | query[i + 1]
    question = query[12:i + 4]
    header = query[:2] + b"\x81\x80" + b"\x00\x01" + (b"\x00\x01" if qtype == 1 else b"\x00\x00") + b"\x00\x00\x00\x00"
    if qtype != 1:
        return header + question
    answer = b"\xc0\x0c" + b"\x00\x01\x00\x01" + b"\x00\x00\x00\x3c" + b"\x00\x04" + bytes(int(p) for p in ip.split("."))
    return header + question + answer


def ask_again(path=None):
    """Before the restart a failed setup asks for: open setup again when it comes back."""
    try:
        with open(path or AGAIN_PATH, "w") as f:
            f.write("1")
    except OSError as e:
        print("setup: couldn't leave the note to come back:", e)


def asked_again(path=None):
    """At start: did a failed setup restart it? Answers once."""
    try:
        os.remove(path or AGAIN_PATH)
        return True
    except OSError:
        return False
