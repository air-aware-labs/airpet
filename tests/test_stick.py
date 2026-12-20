# Drives stick.py (AirPet on the StickS3) against the stubs, on a pretend clock: it
# buttons, its body, the poll, a sniff, an outing (offline into its bag, then unpacked at
# home; online, a find straight away), its screens, the screen going off, and setup when
# there's no token. Plus the button and body rules on their own.
import sys, os
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import M5, requests2, pulse, history, walk, facts, settings, reactions
import stick_input, outing, copycat
import machine as mstub, network as netstub
# its home Wi-Fi is in range here, so a join after the radio has rested finds it
netstub.WLAN.scan_result = netstub.WLAN.scan_result[:2] + [(b"test-net", b"\xaa\xbb\xcc\xdd\xee\x03", 11, -45, 0, False)] + netstub.WLAN.scan_result[2:]
pulse.STATE_PATH = "/tmp/stick_state.json"
pulse.BACKGROUND = False
history.PATH = "/tmp/stick_history.json"
walk.SHELF_PATH = "/tmp/stick_finds.json"
facts.BOOK_PATH = "/tmp/stick_facts.json"
settings.PATH = "/tmp/stick_settings.json"
reactions.PREFS_PATH = "/tmp/stick_prefs.json"
outing.BAG_PATH = "/tmp/stick_bag.log"
outing.OLD_BAG_PATH = "/tmp/stick_bag_old.json"
for p in (pulse.STATE_PATH, outing.BAG_PATH, history.PATH, walk.SHELF_PATH, facts.BOOK_PATH, settings.PATH, reactions.PREFS_PATH,
          "/tmp/stick_last.json", "/tmp/stick_seen.json"):
    try: os.remove(p)
    except OSError: pass

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

# ---- the buttons and the body, on their own ----
b = stick_input.Buttons()
check(b.update({"front": True, "side": False}, 0) == [] and b.update({"front": False, "side": False}, 120) == [("front", "press")], "a click is a press")
b.update({"front": True, "side": False}, 1000)
check(b.update({"front": True, "side": False}, 1000 + stick_input.HOLD_MS) == [("front", "hold")], "kept down, it's a hold, as soon as it counts")
check(b.update({"front": False, "side": False}, 2000) == [], "... and letting go after a hold is nothing more")
# both together: neither counts alone, and after BOTH_MS a grown-up's reset is asked for
b = stick_input.Buttons()
b.update({"front": True, "side": False}, 0)
ev = []
for t in range(100, stick_input.BOTH_MS + 200, 50):
    ev += b.update({"front": True, "side": True}, t)
check(ev == [("both", "hold")], "both held: no hold of either, one both-hold after BOTH_MS: %s" % ev)
check(b.held_for("front", 6000) is None, "... and a button in it isn't held on its own")
check(b.update({"front": False, "side": False}, 6000) == [], "... letting go presses nothing")
b.update({"front": True, "side": False}, 7000)
check(b.held_for("front", 7500) == 500, "a button down on its own says how long")
b.update({"front": False, "side": False}, 7600)
b.update({"front": True, "side": False}, 8000)
b.update({"front": True, "side": True}, 8100)
check(b.update({"front": False, "side": True}, 8300) == [] and b.update({"front": False, "side": False}, 8400) == [], "both pressed briefly: nothing at all")
def feel(body, wobble_g, ms, start=0, step=30, tilt=(0.0, 0.0)):
    """Feed its readings that wobble by wobble_g (a hand) for ms; returns the events."""
    out = []
    for i, t in enumerate(range(0, ms, step)):
        out += body.update((tilt[0], tilt[1], 1.0 + (wobble_g if i % 2 else -wobble_g)), start + t)
    return out
check(feel(stick_input.Body(), 0.001, 4000) == [], "lying on a table, still: no cuddle")
held = stick_input.Body()
check(feel(held, 0.015, 1500) == [], "held calmly, but not yet for long: nothing yet")
check(feel(held, 0.015, 1500, start=1500) == ["cuddle"] and held.cuddling, "held calmly in a hand for a couple of seconds: a cuddle")
check(feel(held, 0.015, 3000, start=3000) == [] and held.cuddling, "... one cuddle however long it goes on, and it knows it is going on")
check(feel(held, 0.3, 600, start=6000) == [] and not held.cuddling, "moved about: the cuddle is over")
knocked = stick_input.Body()
ev = feel(knocked, 0.001, 600)
for t, z in ((600, 1.9), (620, 1.0), (640, 2.2), (660, 1.0)):
    ev += knocked.update((0.0, 0.0, z), t)
ev += feel(knocked, 0.001, 3000, start=700)
check(ev == [], "knocks and bangs on the table: nothing at all")
for axis in (0, 1):
    body = stick_input.Body()
    ev = []
    for i, t in enumerate(range(0, 2000, 250)):
        a = [0.0, 0.0, 0.85]
        a[axis] = 0.5 if i % 2 else -0.5
        ev += body.update(tuple(a), 3000 + t)
    check("rock" in ev, "rocked to and fro along the screen's %s axis: rocking" % "xy"[axis])
upright = stick_input.Body()
check("rock" not in feel(upright, 0.015, 3000, tilt=(0.0, 0.95)), "held upright, the axis taking its weight never swings")
walking = stick_input.Body()
ev = []
for t in range(0, 3000, 40):        # a jolt every step: not a cuddle
    ev += walking.update((0.0, 0.0, 1.7 if (t // 40) % 5 == 0 else 1.0), t)
check(ev == [], "walking along is not a cuddle")

# ---- the loop, on a pretend clock ----
class Clock:
    t = 100000
    def ticks_ms(self): return Clock.t
    def ticks_add(self, a, b): return a + b
    def ticks_diff(self, a, b): return a - b
    def sleep_ms(self, ms): Clock.t += ms
    def time(self):
        import time
        return time.time()
    def localtime(self, t=None):
        import time
        return time.localtime(t)
clk = Clock()

src = open("/w/stick.py").read().replace("\nmain()\n", "\n")
g = {"__name__": "stick"}
exec(src, g)
g["time"] = clk
g["SEEN_PATH"] = "/tmp/stick_seen.json"
g["POWER_LOG_PATH"] = "/tmp/stick_power.log"
g["DAY_LOG_PATH"] = "/tmp/stick_day.log"
g["SNIFF_LOG_PATH"] = "/tmp/stick_sniffs.log"
for p in ("/tmp/stick_day.log", "/tmp/stick_sniffs.log"):
    try: os.remove(p)
    except OSError: pass
import shared
shared.LAST_PATH = "/tmp/stick_last.json"
g["save_last"] = lambda score: shared.save_last(score, "/tmp/stick_last.json")
g["load_last"] = lambda: shared.load_last("/tmp/stick_last.json")
sf = g["sf"]
LABELS_NOW = lambda: g["LABELS"][pet.mood]

cfg = g["load_config"]()
# the servers: pdn unless told otherwise; an API_BASE of one's own beats it
import config as stub_config
check(cfg["api_base"] == "https://api.airawarelabs.com" and cfg["pair_scheme"] == "airtrack://", "it uses pdn: a parent never sees a setting")
stub_config.API_BASE = "https://api.example.test"
check(g["load_config"]()["api_base"] == "https://api.example.test", "an explicit API_BASE wins: a server of one's own")
del stub_config.API_BASE
link = pulse.Pulse(cfg["api_base"], cfg["pair_scheme"], token=cfg["token"], home=cfg["home"], transport=pulse.WIFI, fake=None)
pet = g["Pet"](cfg, link)
sf.begin()
check(pet.voice.muted, "it starts quiet: it lives on a school bag")
check(M5._Speaker.power[-1:] == ["end"], "... and its speaker is switched off: idle, it hisses")

def texts():
    return [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]

def run(ms, step=20, accel=(0.0, 0.0, 1.0)):
    end = Clock.t + ms
    while Clock.t < end:
        pet.tick(Clock.t, accel)
        Clock.t += step

def press(btn, hold=False):
    getattr(M5, btn).down = True
    run(800 if hold else 100)
    getattr(M5, btn).down = False
    run(40)

# the first poll, straight away
M5._Lcd.calls = []
requests2.queue.append(requests2.Resp(200, {"score": 71, "ttl": 3600}))
run(200)
check(len(requests2.calls) == 1 and pet.score == 71 and pet.mood == "happy", "polls at once: 71 is a happy dog")
check("H" in texts() and "71" in texts(), "the strip says H (its initial, with no emoji on the stub) and 71")
check(("fillRect", 0, 0, 135, 30, 0x8DD600) in M5._Lcd.calls, "... on the band's colour, full width")
BATTERY_PILL = ("fillRoundRect", sf.BATTERY_PILL_X, 4, 30, 22, 11, 0xFFFFFF)
check(BATTERY_PILL in M5._Lcd.calls and ("fillRect", sf.BATTERY_PILL_X + 7, 12, 12, 6, 0x00A650) in M5._Lcd.calls,
      "its battery sits on the strip, in its own white pill: 87%% is a green bar")
bolt = lambda: any(c[0] == "fillTriangle" and sf.BATTERY_PILL_X <= c[1] <= sf.BATTERY_PILL_X + 30 and 4 <= c[2] <= 26 for c in M5._Lcd.calls)
check(not bolt(), "... with no bolt: it's on battery")
check(("Press: sniff" in texts() or "Side: menu" in texts()) and "Hold: unpack" not in texts(), "the hint says a press sniffs, or the side opens the menu (nothing to unpack yet)")
check(("fillRoundRect", 65, 4, 66, 22, 11, 0xFFFFFF) in M5._Lcd.calls, "... and the score's pill carries where it is: home")

# Sniff: the front button
M5._Lcd.calls = []
requests2.queue.append(requests2.Resp(200, {"score": 86, "ttl": 3600}))
press("BtnA")
check(len(requests2.calls) == 2 and pet.score == 86, "the front button sniffs: a poll now")
said = pet.saying
check(said and said.split(" ")[-1] in texts(), "... and it says what it smelt: %s" % said)
run(5000)
check(pet.saying is None, "its words fade after a few seconds")
check(pet.tour is not None and pet.tour[0] in facts.TITLES.values(), "... and then it tells an air fact, a word at a time")
M5._Lcd.calls = []
run(600)
check(any(c[0] == "drawString" and c[4] == "Montserrat16" for c in M5._Lcd.calls if len(c) > 4), "the fact fills the screen")
check("Press: next" in texts(), "... saying the front button turns the page")
press("BtnA")
check(pet.tour is not None and pet.tour[2] == 1, "a press: the next page")
M5._Lcd.calls = []
run(300)
check("Press: back" in texts(), "... and on the last page the hint says a press goes back")
press("BtnA")
check(pet.tour is None and pet.screen == "face", "another press: back to its face")
press("BtnA")
run(2000)
check(len(requests2.calls) == 2 and pet.saying == said, "pressed again too soon: the same answer, and no credit spent")
run(5000)

# the menu (6 Nov 2026): the side button opens it and steps down it, the front button picks,
# and the side button goes back to its face from anything it opened
def menu_to(item):
    """From its face: open the menu and step down to item."""
    if pet.screen != "face":
        press("BtnB", hold=True)
    press("BtnB")
    while g["MENU"][pet.menu_at] != item:
        press("BtnB")
M5._Lcd.calls = []
press("BtnB")
check(pet.screen == "menu" and pet.menu_at == 0 and "Menu" in texts() and "Sound: off" in texts() and "Finds" in texts(),
      "the side button opens the menu, sound first: %s" % [t for t in texts()][:10])
M5._Lcd.calls = []
run(2 * g["HINT_SWAP_MS"] + 100)
check("Side: next" in texts() and "Front: choose" in texts(), "... and the hint says which button does what")
for want in ("walk", "copycat", "bag", "shelf", "book", "today", "tricks", "details", "back", "sound"):
    press("BtnB")
    check(g["MENU"][pet.menu_at] == want, "side steps down the menu: %s" % want)
M5._Speaker.power = []
press("BtnA")
check(not pet.voice.muted and pet.screen == "menu", "front on Sound: on, and the menu stays for the next press")
check(M5._Speaker.power[:1] == ["begin"], "... switching the speaker on for the sound it makes")
run(g["SPEAKER_REST_MS"] + 200)
check(M5._Speaker.power[-1:] == ["end"], "... and off again once it's quiet")
M5._Lcd.calls = []
press("BtnA")
check(pet.voice.muted and "Sound: off" in texts(), "a second press: off again, and the row says so")
menu_to("shelf")
press("BtnA")
check(pet.screen == "shelf" and "My finds" in texts(), "front on Finds: its shelf")
for _ in range(len(walk.ORDER) - 1):
    press("BtnA")
check(pet.screen == "shelf" and pet.shelf_at == len(walk.ORDER) - 1, "the front button turns through its finds to the last")
M5._Lcd.calls = []
run(g["HINT_SWAP_MS"] + 100)
check("Press: back" in texts() and "Press: next" not in texts(), "... where the hint says a press goes back")
press("BtnA")
check(pet.screen == "menu", "... and it does: past the last find, back to the menu")
press("BtnB", hold=True)
check(pet.screen == "face", "the side button held: straight back to its face")
menu_to("book")
press("BtnA")
check(pet.screen == "book" and pet.book_at == 0, "its book opens at the first fact")
press("BtnB")
check(pet.screen == "menu" and g["MENU"][pet.menu_at] == "book", "the side button goes back to the menu, on the item it was on")
press("BtnA")
for _ in range(len(facts.ORDER)):
    press("BtnA")
check(pet.screen == "menu", "past the last fact, back to the menu too")
menu_to("today")
M5._Lcd.calls = []
press("BtnA")
check(pet.screen == "today" and "Today" in texts(), "front on Today: today's air")
menu_to("details")
M5._Lcd.calls = []
press("BtnA")
check(pet.screen == "details" and "AirPet" in texts() and "Battery" in texts(), "front on Details: the details")
check("87%, on battery" in texts(), "... with the smoothed level and the power source, nothing that jumps")
press("BtnA")
check(pet.screen == "menu", "... where a press goes back")
menu_to("back")
press("BtnA")
check(pet.screen == "face", "front on Back: its face")
menu_to("bag")
press("BtnA")
check(pet.screen == "face" and pet.saying == "Nothing in my bag yet. Let's go out!", "front on Bag, nothing in it: it says so on its face")
run(5000)
M5._Lcd.calls = []
run(3 * g["HINT_SWAP_MS"] + 100)
check("Side: menu" in texts(), "its face's hint says the side button opens the menu")
# scrolling the menu keeps it open; left alone it goes back to its face; asleep it's its face on waking
press("BtnB")
for _ in range(g["BACK_AFTER"] // 10 + 2):
    run(10000, step=500); press("BtnB")
check(pet.screen == "menu", "scrolling the menu for over a minute keeps it open")
for _ in range(g["BACK_AFTER"] // 10 + 1):  # left alone (kept lit, so the screen-off can't get there first)
    run(10000, step=500); pet.last_touch = Clock.t
check(pet.screen == "face", "left alone, the menu goes back to its face")
press("BtnB")
check(pet.screen == "menu", "the menu again")
pet.sleep(); pet.flush_due = False
check(not pet.awake and pet.screen == "face", "... and when the screen goes off in it, it's back on its face")
press("BtnA")
check(pet.awake and pet.screen == "face", "woken: its face, not the menu")
# a side hold during a fact: straight back to its face
pet.go("book", Clock.t); pet.tell("A fact", ["One page."], Clock.t)
press("BtnB", hold=True)
check(pet.tour is None and pet.screen == "face", "a side hold during a fact: the fact stops and it's back")
run(5000)

# out and about: no button. Carried along for a while, it sets off by itself
open("/tmp/stick_seen.json", "w").write("{}")
pet.seen = {}
import network as net
def walk_for(ms, step=100):
    end, i = Clock.t + ms, 0
    while Clock.t < end:
        pet.tick(Clock.t, (0.0, 0.0, 1.2 if i % 2 else 0.8))
        Clock.t += step
        i += 1
def place(name, n=5):
    return [(("%s-%d" % (name, i)).encode(), bytes([0xaa, 0xbb, ord(name[0]), 0, 0, i]), 6, -60 - i, 3, False) for i in range(n)]
SET_OFF_REAL = outing.SET_OFF_S
outing.SET_OFF_S = 10                # these tests are about what happens out and about: set off as fast as before
M5._Lcd.calls = []
walk_for(4000)
check(pet.out is None, "carried a few seconds: not out yet")
walk_for(8000)
check(pet.out is not None and "Out we go!" in texts(), "carried along for ten seconds: out and about, by itself")
check(pet.tour is not None, "... and on its first outing it explains, a word at a time")
press("BtnB")
check(pet.tour is None and pet.out is not None and pet.screen == "face", "the side button stops its explaining; the outing goes on")
check(pet.seen.get("walk"), "... and it won't explain again")
M5._Lcd.calls = []
walk_for(400)
check(LABELS_NOW()[:1] in texts(), "the strip keeps its mood out and about")
check(("fillRoundRect", 65, 4, 66, 22, 11, 0xFFFFFF) in M5._Lcd.calls and ("fillCircle", 78, 18, 4, sf.INK) in M5._Lcd.calls, "... with a paw print by the score")
check(("fillRoundRect", 6, 36, 46, 22, 11, 0xFFFFFF) in M5._Lcd.calls and "0" in texts(), "... and its bag, empty")

# no Wi-Fi: a sniff goes in its bag, and nothing is sent
net.WLAN.connected = False
nets, pet.cfg["networks"] = pet.cfg["networks"], []
sent_before = len(requests2.calls)
usual_scan = net.WLAN.scan_result
net.WLAN.scan_result = place("park")
M5._Lcd.calls = []
press("BtnA")
run(400)
check(len(pet.bag) == 1 and len(requests2.calls) == sent_before, "offline, a sniff goes in its bag; nothing is sent")
check("remember this" in texts(), "... and it says it'll remember it")
check(pet.bag.items[0]["new"] and pet.bag.items[0]["t"], "... somewhere new, and when")
check(pet.link.resting, "... and offline the radio is off again at once: nothing to keep it on for")
net.WLAN.scan_result = place("road")
walk_for((outing.SNIFF_EVERY + 10) * 1000, step=200)
check(len(pet.bag) == 2 and pet.out.sniffs == 1, "a few minutes on the move: a sniff of its own, into the bag")
run((outing.HOME_S + 10) * 1000, step=200)
check(pet.out is None, "still for a couple of minutes: home again")
check(not pet.bag.ready(), "... and its bag waits for Wi-Fi")
pet.wake(Clock.t)
press("BtnA", hold=True)
check(pet.saying == "I'll unpack when we're home.", "held before the bag's scored: it'll unpack when they're home")
run(5000)

# home Wi-Fi: each sniff is scored for when it was taken
filed = sum(d[1] for d in pet.hist.days.values())
net.WLAN.connected = True
pet.cfg["networks"] = nets
net.WLAN.scan_result = usual_scan
requests2.queue += [requests2.Resp(200, {"score": 70, "ttl": 3600, "location": {"lat": 51.5, "lon": -0.12}}),
                    requests2.Resp(200, {"score": 84, "ttl": 3600, "location": {"lat": 51.512, "lon": -0.101}}),
                    requests2.Resp(200, {"score": 45, "ttl": 3600, "location": {"lat": 51.513, "lon": -0.098}})]
run((g["BAG_HOME_EVERY"] + 5) * 1000, step=200)   # the outing's end found no Wi-Fi: it looks again ten minutes on
sent = [c for c in requests2.calls[sent_before:] if "time" in c[1]]
check(len(requests2.calls) - sent_before == 3, "three requests: its usual poll, and the two from its bag")
check(len(sent) == 2 and all(c[1].get("wifi") and c[1].get("time", "").endswith("Z") for c in sent), "home on Wi-Fi: its bag's sniffs are scored, each with its scan and the time it was taken")
check(sent[0][1]["wifi"][0]["mac"].startswith("aa:bb:70"), "... the scan it took at the park, not the one here")
check(pet.bag.ready() and all("aps" not in x for x in pet.bag.items), "... then the bag is ready, and the scans are gone")
check(sum(d[1] for d in pet.hist.days.values()) == filed + 3 and pet.home_news, "... its bag's scores go in the day's history with the poll's, and it has news")
pet.flush_logs()
rows = [l.split("\t") for l in open("/tmp/stick_sniffs.log").read().strip().split("\n")]
bagged = [r for r in rows if r[2] == "bag"]
check(len(bagged) == 2 and [r[4:7] for r in bagged] == [["84", "51.5120", "-0.1010"], ["45", "51.5130", "-0.0980"]],
      "the sniff log has where each bagged sniff was, with its score: %s" % bagged)
check(all(r[3] == str(x["t"]) for r, x in zip(bagged, pet.bag.items)) and all(r[7] == "wifi" for r in bagged),
      "... timed when it was taken, not when it was scored")
check(any(r[2] != "bag" and r[4:7] == ["70", "51.5000", "-0.1200"] for r in rows), "... and the poll at home too")
check(not any(len(c) > 3 and ("aa:bb" in "\t".join(c)) for c in rows), "... and never a scan")
def last_sniff():
    pet.flush_logs()
    return open("/tmp/stick_sniffs.log").read().strip().split("\n")[-1].split("\t")
OKP = lambda score: pulse.Result(pulse.OK, score=score, ttl=3600, lat=51.52, lon=-0.09)
pet.asked, pet.walk_own = True, True; pet.answer(OKP(61))
check(last_sniff()[2] == "own" and last_sniff()[4] == "61", "its own sniff out and about is logged as its own")
pet.asked, pet.walk_own = True, False; pet.answer(OKP(62))
check(last_sniff()[2] == "asked" and last_sniff()[4] == "62", "... a pressed one as asked")
pet.link.last_source = "home"; pet.answer(OKP(63)); pet.link.last_source = "wifi"
check(last_sniff()[4] == "63" and last_sniff()[7] == "home", "... and one placed at home (the scan wasn't) says so")
n = len(open("/tmp/stick_sniffs.log").read().strip().split("\n"))
pet.answer(pulse.Result(pulse.OK, score=64, ttl=3600))
pet.link.fake = [50]; pet.answer(OKP(65)); pet.link.fake = None
check(len(open("/tmp/stick_sniffs.log").read().strip().split("\n")) == n, "an older server sends no point, and pretend air has no place: nothing is logged")
pet.answer(OKP(66)); pet.answer(OKP(66)); pet.flush_logs()
rows = open("/tmp/stick_sniffs.log").read().strip().split("\n")
check(rows[-1].split("\t")[4] == "66" and rows[-2].split("\t")[4] == "66", "two sniffs alike are two lines, never a repeat count")
pet.saying, pet.badge, pet.anim, pet.tour, pet.fact_after, pet.pose = None, None, None, None, None, "base"   # those answers spoke: quiet again
pet.sleep()
pet.wake(Clock.t, "button")
check(pet.saying and pet.saying.startswith("We're home!") and pet.anim == "hop", "a button wakes it with news: we're home, with a hop")
pet.saying, pet.anim = None, None
M5._Lcd.calls = []
run(2 * g["HINT_SWAP_MS"] + 100)
check(pet.home_news and "Press: our trip" in texts() and ("fillRoundRect", 6, 36, 46, 22, 11, sf.ORANGE) in M5._Lcd.calls, "the bag turns orange, and the hint says press for our trip")
had = sum(pet.shelf_.counts.values())
finds = [x["find"] for x in pet.bag.items if x["find"]]
M5._Lcd.calls = []
press("BtnA")
check(pet.screen == "unpack" and "Our trip" in texts() and any(t.endswith("2 sniffs") for t in texts()), "a press: the trip, on one page")
press("BtnA")
check(len(pet.bag) == 0 and sum(pet.shelf_.counts.values()) == had + len(finds) == had + 2, "a press: its finds go on the shelf (%s), and the bag's empty" % finds)
check(pet.screen == "today" and pet.from_trip and not pet.home_news, "... and today's chart follows the trip")
if pet.tour is not None:
    pet.end_tour()                      # the outing's fact, over the chart
press("BtnA")
check(pet.screen == "face" and not pet.from_trip, "a press on that chart goes back to its face")
press("BtnB", hold=True)

# online out and about (the home Wi-Fi still in range: the radio rested, so the sniff joins first): a find straight away
walk_for(12000)
check(pet.out is not None and pet.tour is None, "out again, without the explanation")
walk_for(1500)                      # it hops up as it sets off: a press waits for that
net.WLAN.scan_result = place("wood") + [netstub.WLAN.scan_result[2]]
requests2.queue.append(requests2.Resp(200, {"score": 88, "ttl": 3600}))
pet.wake(Clock.t)
had = sum(pet.shelf_.counts.values())
M5._Lcd.calls = []
press("BtnA")
run(400)
check(len(pet.out.finds) == 1 and sum(pet.shelf_.counts.values()) == had + 1 and len(pet.bag) == 0, "online, a sniff somewhere new turns something up at once: %s" % pet.out.finds)
check(any(t.startswith("A ") or t.startswith("An ") for t in texts()), "... and it holds it up and names it")
net.WLAN.scan_result = usual_scan
run((outing.HOME_S + 10) * 1000, step=200)
check(pet.out is None and len(pet.bag) == 0, "home again, nothing to unpack")
pet.wake(Clock.t)
run(5000)                           # its "What an outing!", if it was awake for it, fades
press("BtnA", hold=True)
check(pet.saying == "Nothing in my bag yet. Let's go out!", "held with an empty bag: let's go out")
run(5000)
press("BtnB")
press("BtnB", hold=True)
check(pet.screen == "face", "round to its face")

outing.SET_OFF_S = SET_OFF_REAL

# a knock does nothing; held calmly it's cuddled; left alone, the screen goes off; a button wakes it, a lift doesn't
run(400)
pet.tick(Clock.t, (0.0, 0.0, 1.9)); Clock.t += 20
pet.tick(Clock.t, (0.0, 0.0, 1.0)); Clock.t += 20
check(pet.anim not in ("cuddle", "paddle"), "a knock on the case: nothing (its idle wag aside): %s" % pet.anim)
for i in range(150):                 # held calmly in a hand for a few seconds (the knock leaves the window first)
    pet.tick(Clock.t, (0.0, 0.0, 1.015 if i % 2 else 0.985)); Clock.t += 20
check(pet.anim == "cuddle", "held calmly: it's cuddled, eyes shut and hearts")
for i in range(100):                 # ... and goes on enjoying it while it lasts
    pet.tick(Clock.t, (0.0, 0.0, 1.015 if i % 2 else 0.985)); Clock.t += 20
check(pet.anim == "cuddle", "... for as long as it goes on")
run(2000)
check(pet.anim != "cuddle", "put down: the cuddle ends")
M5._Lcd.calls = []
run((g["OFF_AFTER"] + 1) * 1000)
check(not pet.awake and ("setBrightness", 0) in M5._Lcd.calls, "left alone, the screen goes off")
check(mstub.freqs and mstub.freqs[-1] == g["SLOW_MHZ"] * 1000000, "... and the CPU slows down, nothing being in flight")
pet.handled = False
pet.tick(Clock.t, (0.0, 0.0, 1.0)); Clock.t += 20
check(not pet.handled, "lying still is not handling")
pet.tick(Clock.t, (0.3, 0.0, 1.2)); Clock.t += 20
check(not pet.awake and pet.handled, "a lift leaves it asleep (lift-to-wake missed too often), but counts as handling")
press("BtnA")
check(pet.awake, "a button brings it back")
check(mstub.freqs[-1] == g["FAST_MHZ"] * 1000000, "... at full speed")
# a job while it sleeps (a scheduled poll) runs at full speed, then the clock drops again
run((g["OFF_AFTER"] + 1) * 1000)
check(not pet.awake, "asleep again")
requests2.queue.append(requests2.Resp(200, {"score": 73, "ttl": 3600}))
pet.next_poll = Clock.t; pet.handled = False
pet.last_full = lf = Clock.t                 # a full tick just ran: else two looks can cross its second (flaky)
pet.tick(Clock.t, (0.0, 0.0, 1.0)); Clock.t += 60
pet.tick(Clock.t, (0.0, 0.0, 1.0)); Clock.t += 60
check(pet.last_full == lf, "asleep, a tick is only a look: the housekeeping waits for its second")
run(1500)                                    # ... and within a second the due poll runs
check(pet.score == 73 and not pet.awake and mstub.freqs[-1] == g["SLOW_MHZ"] * 1000000, "a poll in its sleep: full speed for the job, then slow again (%s MHz)" % (mstub.freqs[-1] // 1000000))
pet.wake(Clock.t)                            # the tests that follow expect it awake
# a hold counts while the button is still down: it answers before the thumb lifts
run(500)
M5.BtnA.down = True
run(stick_input.HOLD_MS + 150)
check(pet.saying and M5.BtnA.down, "held: it answers while the button is still down, not on letting go")
M5.BtnA.down = False
run(5000)

# no token: setup, with the QR for the app
import network as net, socket as sock
cfg2 = dict(cfg); cfg2["token"] = None; cfg2["networks"] = []
link2 = pulse.Pulse(cfg2["api_base"], cfg2["pair_scheme"], token=None, transport=pulse.WIFI)
pet2 = g["Pet"](cfg2, link2)
check(not pet2.can_poll, "no token: nothing to poll with")
M5._Lcd.calls = []; net.ap_calls = []
pet2.open_setup(); pet2.tick(Clock.t, (0.0, 0.0, 1.0))
check("Getting ready..." in texts(), "setup says so at once: the scan and its own network take seconds, and a held button mustn't look ignored")
qrs = [c[1] for c in M5._Lcd.calls if c[0] == "drawQR"]
check(qrs and qrs[0].startswith("airtrack://setup/AirPet?h=1") and "Set me up" in texts() and ("Scan me with" in texts() or "open http://airtrack" in texts()), "setup: a QR the AirTrack app reads: %s" % (qrs[0] if qrs else None))
check(qrs[0].count(",") <= 2, "... carrying three networks at most, so it stays readable on a small screen")
check(("config", {"essid": "AirPet", "authmode": 0}) in net.ap_calls, "... and its own open network is up")
check(("config", {"txpower": g["TX_POWER"]}) in net.ap_calls, "... with the radio kept at the lower power (it was restarting in setup)")
M5._Lcd.calls = []
for _ in range(400):
    pet2.tick(Clock.t, (0.0, 0.0, 1.0)); Clock.t += 20
check(M5._Lcd.calls == [], "... and nothing redraws while it waits: the words no longer take turns")
pet2.dirty = True; pet2.tick(Clock.t, (0.0, 0.0, 1.0))
check("Scan me with" in texts() and "open http://airtrack" not in texts(), "... and under it only \"scan me\": the web route is not on the screen (hard to read)")
check(("setBrightness", g["QR_BRIGHT"]) in M5._Lcd.calls and ("setBrightness", g["BRIGHT"]) not in M5._Lcd.calls, "... on a dimmed screen: at full the white bleached the QR for a camera")
check(any(c[0] == "drawQR" and c[2:] == (8, 29, sf.QR_SIZE) for c in M5._Lcd.calls), "... and the QR as wide as an 8 px quiet zone allows")
# left on the QR: the screen goes off, then its network rests; a button brings both back (19 Dec 2026)
def setup_run(ms, step=500):
    end = Clock.t + ms
    while Clock.t < end:
        pet2.tick(Clock.t, (0.0, 0.0, 1.0)); Clock.t += step
pet2.last_touch = Clock.t
setup_run(g["SETUP_OFF_AFTER"] * 1000 - 5000)
check(pet2.awake and not pet2.portal.resting, "on the QR, under two minutes: the screen stays on")
setup_run(10000)
check(not pet2.awake and ("setBrightness", 0) in M5._Lcd.calls, "two minutes on: the screen goes off")
setup_run(60000)
check(not pet2.portal.resting, "... but its network stays a while: a phone that scanned just before still has to join it")
net.stations[:] = ["phone"]
setup_run(70000)
check(not pet2.portal.resting, "... and a phone on its network keeps it up")
net.stations[:] = []
net.sta_calls[:] = []
setup_run(2000)
check(pet2.portal.resting and pet2.portal.ap is None and ("active", False) in net.sta_calls,
      "... with nobody on it after that, its network rests, and the station side goes off too")
net.ap_calls = []
pet2.press("front", "press", Clock.t)
check(pet2.awake and not pet2.portal.resting and ("config", {"essid": "AirPet", "authmode": 0}) in net.ap_calls
      and ("config", {"txpower": g["TX_POWER"]}) in net.ap_calls, "a press: the screen and its network come back, at the lower power")
check(not pet2.saying, "... and it doesn't say a remark behind the QR")
M5._Lcd.calls = []; setup_run(1000)
check(any(c[0] == "drawQR" for c in M5._Lcd.calls), "... showing the QR again")
pet2.portal.phase, pet2.portal.fail_code = "failed", "wifi_timeout"
pet2.portal.fail_detail = {"status": 204, "tries": 2, "seen": True, "rssi": -64, "channel": 6, "auth": 3}
check(g["setup_note"](pet2.portal) == "failed wifi_timeout status=204 tries=2 rssi=-64 ch=6 auth=3", "a failed join goes in the day log with what was found, never the name")
pet2.portal.phase, pet2.portal.fail_detail = "form", None
M5._Lcd.calls = []
pet2.close_setup()
check(("setBrightness", g["BRIGHT"]) in M5._Lcd.calls, "leaving setup brings the brightness back")
# every screen, drawn with only the calls the StickS3's canvas really has (checked on the
# device, 15 Oct 2026: it has no drawFastHLine, and calling one froze it mid-game)
DEVICE_CALLS = {"fillRoundRect", "drawRoundRect", "fillTriangle", "fillCircle", "drawCircle", "fillRect", "fillScreen",
                "drawPng", "drawQR", "setTextColor", "setTextSize", "setFont", "drawString", "push", "drawLine",
                "delete", "setBrightness", "newCanvas"}
M5._Lcd.calls = []
sf.face("happy", "trot_0", "Happy", 71, hint="Sniff", bag=(2, False), lead=True, hearts=3, badge=("daisy", 2), where="out")
sf.face("happy", "base", "Happy", 71, hint="Hold: unpack", bag=(3, True), where="home")
sf.face("yucky", "base", "Poorly", 12, speech="Cough! Let's find a park.")
sf.face("panting", "base", "Panting", None, hint="No Wi-Fi")
for pop in (None, 0, 3, 8):
    sf.shelf({"daisy": 2}, 4, pop, "Next"); sf.shelf({}, 9, pop, "Next")
sf.book(facts.ORDER, facts.TITLES, ["particles"], 0, "Next"); sf.book(facts.ORDER, facts.TITLES, [], 3, "Next")
sf.fact("Tiny particles", facts.PAGES["particles"][0], 0, 2)
sf.today([70, None, 85, 40, 15, None, 66, None, None, None, None, None], 6, 66, "Best: 85 at 4am", "Back to its face")
sf.details("AirPet", pet.detail_rows(Clock.t), "Hold: set up")
sf.outing((8, 4), (9, 10), [85, 40, None], (85, (8, 4)), (40, (8, 40)), ["butterfly", "stick"], "happy"); sf.outing(None, None, [50], None, None, [], "yucky")
check(sf.strip([85, None]) == [85, None] and len(sf.strip(list(range(200)))) == sf.STRIP_MAX, "the unpacking strip: a block a sniff, or past %d, groups" % sf.STRIP_MAX)
check(sf.strip([None] * 30 + [90] * 30)[0] is None and sf.strip([None] * 30 + [90] * 30)[-1] == 90, "... each group the average of its known scores")
M5._Lcd.calls = []
sf.outing((8, 4), (9, 0), [70] * 200, (70, None), (70, None), [], "happy")
check(all(c[3] > 0 for c in M5._Lcd.calls if c[0] == "fillRoundRect" and c[2] == 58), "200 sniffs still draw blocks with a width")
for phase in ("form", "joining", "done", "failed"):
    sf.setup_screen(phase, "airtrack://setup/x", 'Can\'t find a Wi-Fi network called "Made-up network". Check the spelling: capitals count.', True, True)
sf.message("Hello", ["one", "two"], "Next")
used = set(c[0] for c in M5._Lcd.calls)
check(used <= DEVICE_CALLS, "every screen uses only drawing calls the device has: %s" % sorted(used - DEVICE_CALLS))
M5._Lcd.calls = []
sf.setup_screen("form", "airtrack://setup/x", can_cancel=True)
check("Hold: back" in texts(), "set up already, setup offers the usual hint to go back: %s" % [t for t in texts() if "back" in t.lower()])
M5._Lcd.calls = []
sf.today([70] * 7 + [None] * 5, 6, 70, "Best: 85 at 4am")
labels = [c for c in M5._Lcd.calls if c[0] == "drawString" and c[1] in ("6am", "12", "6pm", "noon")]
check([c[1] for c in labels] == ["6am", "12", "6pm"], "today's hours are 6am, 12, 6pm: \"noon\" ran into its neighbours on the device")
why = 'Can\'t find a Wi-Fi network called "Made-up network". Check the spelling: capitals count.'
M5._Lcd.calls = []
sf.setup_screen("failed", why=why)
check(" ".join(t for t in texts() if t not in ("That didn\'t", "work")) == why, "a failed setup shows the whole reason, the network named: %s" % texts())

# ---- its battery: smoothed on its face, logged on flash ----
bat = shared.Battery(keep=5)
check(bat.shown() is None, "before the first reading there is nothing to show")
for lvl in (80, 81, 80, 95, 80):            # a spike while Wi-Fi transmits
    bat.feed(lvl, False)
check(bat.shown() == (80, False), "the face shows the median of the last few readings, so a spike doesn't show: %s" % (bat.shown(),))
bat.feed(60, True)
check(bat.shown() == (60, True), "plugged in, the old readings are dropped: the cell really has stepped")
bat.feed(None, True)
check(bat.shown() == (60, True), "an unreadable level keeps the last good one")
check(shared.Battery().feed(None, False) is None and shared.Battery().shown() is None, "nothing read yet: nothing shown")
b2 = shared.Battery(); b2.feed(None, False)
check(b2.shown() == (None, False), "... but once the power source is known it is shown, level or not")
# the face draws the smoothed level and a bolt on USB
pet.go("face", Clock.t)
pet.wake(Clock.t)                            # the screen may have gone off: nothing is drawn asleep
pet.battery = shared.Battery()
M5._Power.level, M5._Power.vbus = 12, 5000
pet.next_battery = Clock.t
M5._Lcd.calls = []
run(100)
check(BATTERY_PILL in M5._Lcd.calls and ("fillRect", sf.BATTERY_PILL_X + 7, 12, 2, 6, 0xE0362C) in M5._Lcd.calls,
      "nearly flat: a sliver of red, never nothing")
check(bolt(), "... and a bolt across it: it's on USB")
M5._Power.level, M5._Power.vbus = 87, 0
# the power log: a line at boot and every few minutes, capped so it can't fill its flash
LOG = "/tmp/stick_power.log"
try: os.remove(LOG)
except OSError: pass
log = shared.PowerLog(LOG, max_bytes=400)
log.note("boot: power on (or a brownout)")
log.sample()
lines = open(LOG).read().strip().split("\n")
check(len(lines) == 2 and lines[0].endswith("\tboot: power on (or a brownout)"), "a boot line, then a sample: %s" % lines[0])
cols = lines[1].split("\t")
check(cols[2:] == ["87", "3910", "bat"], "a sample is level, millivolts and the power source: %s" % cols)
for _ in range(40):
    log.sample()
n = len(open(LOG).read().strip().split("\n"))
check(n < 42 and os.stat(LOG)[6] <= 400 + 40, "past the cap the older half goes: %d lines kept" % n)
pet.next_power_log = Clock.t
pet.power_log = shared.PowerLog(LOG)
for _ in range(5):
    pet.dozing()                             # the main loop asks every tick; the tests have no main loop
run(100)
check(len(open(LOG).read().strip().split("\n")) == n + 1, "the loop adds a line when one is due")
last = open(LOG).read().strip().split("\n")[-1].split("\t")
check(len(last) == 6 and last[5].startswith("doze=") and ("awake:" in last[5] or "usb:" in last[5]), "... with the doze tally: how much it dozed and why not: %s" % last[5])
# left asleep on the unpack page (in a bag, say), it can still set off: sleep takes it back to its face
pet.go("unpack", Clock.t)
pet.sleep()
check(pet.screen == "face" and not pet.awake, "asleep on the unpack page, it is back on its face, so an outing can start")
pet.wake(Clock.t)

# a bag sniff the server keeps refusing is dropped after a few tries, or it would block the rest for good
pet.bag.clear()
pet.bag.add(None, [{"mac": "aa:bb:cc:dd:ee:09", "rssi": -50}], False)
pet.bag.add(None, [{"mac": "aa:bb:cc:dd:ee:10", "rssi": -50}], False)
net.WLAN.connected = True
pet.out, pet.asked, pet.handled = None, False, False
pet.next_poll = Clock.t + 10 ** 9            # no poll due meanwhile: it would eat the queued replies
for _ in range(g["BAG_TRIES"]):
    requests2.queue.append(requests2.Resp(403, {"detail": "needs premium"}))
    pet.next_bag = Clock.t
    run(600)
    Clock.t += g["POLL_RETRY"] * 1000
check(pet.bag.items[0].get("tries") == g["BAG_TRIES"] and pet.bag.items[0].get("score", 1) is None and "score" in pet.bag.items[0] or pet.bag.pending() == 1,
      "after %d refusals the first sniff is let go and the next one is up: pending %s" % (g["BAG_TRIES"], pet.bag.pending()))
requests2.queue.append(requests2.Resp(200, {"score": 77, "ttl": 3600}))
pet.next_bag = Clock.t
run(600)
check(pet.bag.pending() is None and pet.bag.ready(), "... and the second scores, so the bag is ready to unpack")
# the radio rests between jobs: off after a while with nothing to do, back on for a sniff
pet.go("face", Clock.t); pet.wake(Clock.t)
pet.out, pet.asked, pet.handled = None, False, False
pet.next_poll, pet.next_bag = Clock.t + 10 ** 9, Clock.t + 10 ** 9
pet.bag.clear()
netstub.sta_calls[:] = []; netstub.WLAN.connected = True; pet.link.resting = False
pet.radio_idle_since = Clock.t
run((g["RADIO_REST_S"] + 2) * 1000, step=200)
check(("active", False) in netstub.sta_calls and pet.link.resting and not netstub.WLAN.connected, "nothing to do for half a minute: the radio goes off")
check(pet.note() is None, "... and the hint says nothing about it: offline is its normal state now")
M5._Lcd.calls = []
pet.go("details", Clock.t); pet.wake(Clock.t); run(100)
check("off till needed" in texts(), "the details say the Wi-Fi is off till needed")
pet.go("face", Clock.t)
netstub.sta_calls[:] = []; netstub.ap_calls[:] = []
requests2.queue.append(requests2.Resp(200, {"score": 66, "ttl": 3600}))
n0 = len(requests2.calls)
press("BtnA"); run(600)
check(("active", True) in netstub.sta_calls and netstub.WLAN.connected and len(requests2.calls) == n0 + 1 and pet.score == 66,
      "a sniff brings the radio back: a join, then the poll (%d requests, score %s)" % (len(requests2.calls) - n0, pet.score))
check(("config", {"pm": netstub.WLAN.PM_POWERSAVE}) in netstub.ap_calls and ("config", {"txpower": g["TX_POWER"]}) in netstub.ap_calls,
      "... joined with power save on and the transmit power capped")
check(not pet.link.resting, "... and it is not resting while the answer is fresh")

# a button wake brings the radio back ahead of the sniff that usually follows, so the sniff is quick
pet.radio_idle_since = Clock.t
run((g["RADIO_REST_S"] + 2) * 1000, step=200)
check(pet.link.resting, "left again: the radio is off")
pet.sleep(); netstub.sta_calls[:] = []; n0 = len(requests2.calls)
pet.next_warm = Clock.t
press("BtnA")
run(300)
check(pet.awake and ("active", True) in netstub.sta_calls and netstub.WLAN.connected and not pet.link.resting and len(requests2.calls) == n0,
      "a button from dark: it wakes and the radio comes back, with no request made")
c0 = netstub.WLAN.connect_calls
requests2.queue.append(requests2.Resp(200, {"score": 61, "ttl": 3600}))
press("BtnA"); run(600)
check(netstub.WLAN.connect_calls == c0 and pet.score == 61, "... so the sniff that follows needs no join (%d joins, score %s)" % (netstub.WLAN.connect_calls - c0, pet.score))
pet.link.radio_off(); pet.next_warm = Clock.t + 10 ** 6
pet.sleep(); press("BtnA")
check(pet.link.resting and not pet.queue, "woken again within the minute: the radio stays off")
# dozing: light sleep between ticks only asleep, on battery, radio off, nothing in flight, not out, not in setup
pet.go("face", Clock.t); pet.sleep()
pet.out, pet.job, pet.queue[:] = None, None, []
pet.link.radio_off()
M5._Power.vbus = 0; pet.battery = shared.Battery(); pet.battery.feed(60, False)
check(pet.dozing(), "asleep on battery with the radio off and nothing to do: it dozes")
pet.battery.feed(60, True)
check(not pet.dozing(), "... not on USB: light sleep would drop the serial link")
pet.battery.feed(60, False); pet.link.resting = False
check(not pet.dozing(), "... not with the radio on")
pet.link.resting = True; pet.wake(Clock.t)
check(not pet.dozing(), "... not awake")
pet.sleep(); pet.out = outing.Outing(Clock.t)
check(not pet.dozing(), "... not out and about")
pet.out = None
pet.queue.append(("join", pet.link.join_job([])))
check(not pet.dozing(), "... not with a job queued")
pet.queue[:] = []
check(pet.dozing(), "... otherwise, yes")
pet.wake(Clock.t)
# off Wi-Fi for the day, unasked polls back off by doubling instead of scanning every minute
pet.go("face", Clock.t); pet.wake(Clock.t)
pet.out, pet.asked, pet.handled = None, False, False
nets2, pet.cfg["networks"] = pet.cfg["networks"], []
pet.link.radio_off(); pet.no_wifi_wait = g["POLL_NO_WIFI"]
waits = []
for _ in range(3):
    pet.next_poll = Clock.t
    run(600)
    waits.append((pet.next_poll - Clock.t) // 1000)
check(all(abs(w - e) <= 1 for w, e in zip(waits, (60, 120, 240))), "no network: the next unasked poll is a minute on, then two, then four: %s" % waits)
run(1000)
check(pet.link.resting, "... and between them the radio is off")
pet.cfg["networks"] = nets2
requests2.queue.append(requests2.Resp(200, {"score": 69, "ttl": 3600}))
pet.next_poll = Clock.t; run(600)
check(pet.score == 69 and pet.no_wifi_wait == g["POLL_NO_WIFI"], "home again, a poll succeeds and the back-off resets")

# an offline sniff scans once: the failed join's scan is reused for its bag
pet.link.radio_off()
usual = netstub.WLAN.scan_result
netstub.WLAN.scan_result = place("field")
run(6000)                                    # its last words fade first: a press mid-speech is swallowed
pet.out, pet.motion = outing.Outing(Clock.t), outing.Motion(Clock.t)   # a fresh outing, not one "still for two minutes"
pet.sniff_ready, pet.saying = Clock.t, None
before_scans, before_bag = netstub.WLAN.scan_calls, len(pet.bag)
press("BtnA"); run(600)
check(len(pet.bag) == before_bag + 1 and netstub.WLAN.scan_calls - before_scans == 1,
      "offline out and about, a sniff scans once, not twice (%d scans)" % (netstub.WLAN.scan_calls - before_scans))
pet.out = None; netstub.WLAN.scan_result = usual; run(5000)

# scanning for the setup page brings the radio up properly, so a cancelled setup can't leave it on while "resting"
pet.link.radio_off()
pet.link.scan_names()
check(not pet.link.resting, "a setup scan marks the radio as up")
# the day log: one line per thing that happened, so a day out can be read back
pet.sleep(); press("BtnA")                   # a button from dark: a wake the log should name
check(pet.awake, "a button wakes it from dark")
on_flash = open("/tmp/stick_day.log").read() if "stick_day.log" in os.listdir("/tmp") else ""
check(any(l.endswith("\twake\tbutton") for l in pet.day.pending) and not on_flash.rstrip("\n").endswith("\twake\tbutton"),
      "awake, the wake line waits in memory: a flash write before the first draw left its screen dark for 8 s")
pet.sleep()
check(pet.day.pending, "... and going to sleep doesn't write inside the tick, where it would count as a slow one")
pet.log_tick()                               # the main loop's step after the tick
day = open("/tmp/stick_day.log").read()
check(not pet.day.pending and "\twake\tbutton" in day, "after the tick, going to sleep writes what was waiting")
pet.wake(Clock.t)
def logged(what, detail=""):
    return any(l.split("\t")[2:3] == [what] and detail in (l.split("\t")[3] if len(l.split("\t")) > 3 else "") for l in day.split("\n") if l)
check(logged("poll", "ok score=71") and logged("poll", "asked") and logged("poll", "unasked"), "the day log has its polls, asked and unasked, with the score")
check(logged("sniff", "pressed") and logged("sniff", "repeat") and logged("sniff", "own"), "... the sniffs: pressed, repeated, its own")
check(logged("join", "ok") and logged("join", "fail"), "... joins that worked and joins that didn't")
check(logged("out", "start") and logged("out", "end"), "... outings starting and ending")
check(logged("bag", "kept") and logged("bag", "scored") and logged("bag", "dropped"), "... its bag: kept, scored, and the one it gave up on")
check(not logged("wake", "lift") and logged("wake", "button") and logged("sleep") and logged("radio", "off"), "... wakes by button (never a lift), sleeps, and the radio resting")
check("aa:bb" not in day and "test-net" not in day, "... and no network names or scans anywhere in it")
bl = shared.FlashLog("/tmp/stick_buffered.log", buffered=True)
try: os.remove("/tmp/stick_buffered.log")
except OSError: pass
for i in range(shared.FlashLog.PENDING_MAX + 5):
    bl.note("feel", "rock %d" % i)
check(len(bl.pending) == shared.FlashLog.PENDING_MAX and bl.dropped == 5 and "stick_buffered.log" not in os.listdir("/tmp"),
      "a buffered log never writes by itself: past its cap the oldest lines go, counted")
bl.flush()
kept = open("/tmp/stick_buffered.log").read().strip().split("\n")
check("\tdropped\t" in kept[0] and kept[-1].endswith("rock %d" % (shared.FlashLog.PENDING_MAX + 4)) and not bl.pending and not bl.dropped,
      "... and the write says how many went: %s" % kept[0])
pet.day.flush()
for i in range(g["LOG_FLUSH_LINES"]):
    pet.day.note("feel", "rock %d" % i)
pet.log_tick()
check(len(pet.day.pending) == g["LOG_FLUSH_LINES"], "awake, many waiting lines still wait: the screen is on")
pet.sleep(); pet.flush_due = False
pet.log_tick()
check(not pet.day.pending, "asleep, many waiting lines are written")
pet.wake(Clock.t)
pet.power_log = shared.PowerLog(LOG, buffered=True)
pet.sleep(); pet.wake(Clock.t)
pet.power_log.sample("awake")
check(pet.power_log.pending, "an awake power sample waits in memory")
pet.sleep()
pet.next_power_log = Clock.t
pet.power_tick(Clock.t)
pet.log_tick()
check(not pet.power_log.pending and open(LOG).read().strip().split("\n")[-1].split("\t")[5].startswith("doze="),
      "asleep, a power sample goes straight to flash, and the awake one with it")
pet.wake(Clock.t)
# a write that keeps failing (flash full) is tried twice, then its lines go, counted: no retry every tick
fb = shared.FlashLog("/tmp/no_such_dir/x.log", buffered=True)
for i in range(50):
    fb.note("feel", "rock %d" % i)
fb.flush()
check(len(fb.pending) == 50 and fb.failed == 1, "a failed write keeps its lines for one more try")
fb.flush()
check(not fb.pending and fb.dropped == 50, "... a second failure lets them go, counted: %d" % fb.dropped)
# one write never takes more than half the file, so a backlog can't trim it away
try: os.remove("/tmp/stick_big.log")
except OSError: pass
big = shared.FlashLog("/tmp/stick_big.log", max_bytes=1000, buffered=True)
for i in range(100):
    big.note("feel", "rock %d" % i)
big.flush()
check(os.stat("/tmp/stick_big.log")[6] <= 600 and "rock 99" in open("/tmp/stick_big.log").read() and "\tdropped\t" in open("/tmp/stick_big.log").read(),
      "a big backlog keeps its newest lines, half the file at most, and says how many went")
# a poll's score is saved when the screen is dark, not as the answer arrives (two writes took 16 s, 3 Nov 2026)
shared.save_last(11, "/tmp/stick_last.json")
pet.wake(Clock.t)
pet.answer(pulse.Result(pulse.OK, score=63, ttl=600))
check(shared.load_last("/tmp/stick_last.json") == 11 and pet.state_due, "awake, the new score waits: %s" % shared.load_last("/tmp/stick_last.json"))
pet.log_tick()
check(shared.load_last("/tmp/stick_last.json") == 11, "... even when the loop runs, while the screen is on")
pet.sleep(); pet.log_tick()
check(shared.load_last("/tmp/stick_last.json") == 63 and not pet.state_due, "... and asleep it is saved")
pet.wake(Clock.t)
fl = shared.FlashLog("/tmp/stick_flash.log", max_bytes=200)
fl.note("boot", "hard reset"); fl.note("sleep")
lines = open("/tmp/stick_flash.log").read().strip().split("\n")
check(lines[0].endswith("\tboot\thard reset") and lines[1].endswith("\tsleep"), "a flash log line is time, uptime, what and, if any, detail")
for _ in range(40):
    fl.note("error", "loop: boom")             # a fault every tick must not flood the log
fl.note("wake", "lift")
lines = open("/tmp/stick_flash.log").read().strip().split("\n")
kinds = [l.split("\t")[2] for l in lines]
check(kinds.count("error") == 1 and "repeat" in kinds and kinds[-1] == "wake" and "x39" in lines[kinds.index("repeat")],
      "the same line again within a minute is counted, not written: one error, a repeat count, then the next thing: %s" % kinds)
with open("/tmp/stick_flash.log", "ab") as f:
    f.write(b"\xff\xfe torn\n" * 20)             # junk a brownout could leave; the trim must not raise
fl.note("boot", "after junk")
check("after junk" in open("/tmp/stick_flash.log", "rb").read().decode("utf-8", "ignore"), "junk in the file never stops a write")
# the doze tally is time, not ticks: a dozed stretch of 600 ms outweighs ten awake ticks of 20 ms
pet.doze_tally, pet.doze_prev = {}, None
pet.sleep(); pet.link.radio_off(); pet.out = None; pet.queue[:] = []; pet.battery.feed(60, False)
for _ in range(10):
    pet.dozing(); Clock.t += 60               # dozing, 60 ms a tick
pet.wake(Clock.t)
for _ in range(10):
    pet.dozing(); Clock.t += 20               # awake, 20 ms a tick
pet.dozing()
s = pet.doze_summary()
check(s.startswith("doze=7") and "awake:0" in s and " ls=0/0ms err=0 <80:0" in s, "the share is of time: 600 ms dozed against 200 awake is about 75%%, not 50; and how the sleeps went: %s" % s)
# sprites come from pack files: one file a folder, read a slice at a time
import json as _json
os.mkdir("/tmp/sprites_test") if "sprites_test" not in os.listdir("/tmp") else None
blobs = {"base": b"\x89PNG base", "blink": b"\x89PNG blink!!"}
idx, at, body = {}, 0, b""
for k in sorted(blobs):
    idx[k] = [at, len(blobs[k])]; body += blobs[k]; at += len(blobs[k])
head = _json.dumps(idx).encode()
with open("/tmp/sprites_test/happy.pack", "wb") as f:
    f.write(b"PACK" + len(head).to_bytes(4, "big") + head + body)
sf.SPRITES, sf._have_art = "/tmp/sprites_test", None
sf._png.clear(); sf._packs.clear()
check(sf._art(), "a folder's pack counts as artwork on the device")
check(sf._pose_png("happy", "blink") == b"\x89PNG blink!!" and sf._pose_png("happy", "base") == b"\x89PNG base", "a pose is read as a slice of its folder's pack")
check(sf._pose_png("happy", "trot_1") == b"\x89PNG base", "a pose the pack lacks falls back to base")
check(sf._load("/tmp/sprites_test/finds/pebble_56.png") is False, "a folder with no pack and no file: nothing, quietly")
sf.SPRITES, sf._have_art = "/flash/sprites_stick", None
sf._png.clear(); sf._packs.clear()
# a scored bag nobody unpacked doesn't stop the next outing's sniffs (4 Nov 2026: a whole trip
# went "bag full" because yesterday's ten were scored but never unpacked)
pet.bag.clear()
for _ in range(10):
    pet.bag.add(None, [{"mac": "aa:bb:00:00:00:01", "rssi": -60}], False)
for i in range(10):
    pet.bag.scored(i, 80)
pet.remembered([{"mac": "aa:bb:00:00:00:02", "rssi": -60}])
check(len(pet.bag) == 11 and pet.bag.pending() == 10 and pet.saying == "Ooh! I'll remember this one.",
      "ten scored and not unpacked: the next sniff still goes in its bag")
pet.saying = None
pet.log_tick(); pet.wake(Clock.t); pet.bag.scored(10, 70)   # (the loop step after the last sleep, first)
pet.log_tick()
check(pet.bag.queued, "awake, a bag score waits: no flash write on a lit screen")
pet.sleep(); pet.flush_due = False; pet.log_tick()
check(not pet.bag.queued and pet.bag.ready() and "aa:bb" not in open(outing.BAG_PATH).read(),
      "asleep, the loop writes it, and with all scored the scans leave the flash")
# a scheduled check with no network: its scan goes in the bag, quietly, if it's somewhere new
pet.bag.clear(); pet.bag_place = None; pet.queue[:] = []; pet.asked = False
net.WLAN.connected = False
pet.poll_now()
check(pet.queue and pet.queue[-1][0] == "check", "a check with no network takes a quiet look, not a poll")
pet.queue[:] = []
def spot(prefix):
    aps = [{"mac": "%s:00:00:00:%02x" % (prefix, i), "rssi": -60} for i in range(5)]
    pet.link.last_place = set(hash(a["mac"]) for a in aps)   # as look_job leaves it
    return aps
pet.sleep(); pet.flush_due = False
wait = pet.no_wifi_wait
pet.checked(spot("aa:bb"))
check(len(pet.bag) == 1 and pet.bag.items[0]["new"] is False and not pet.saying, "somewhere new: into the bag, without a word")
check(pet.no_wifi_wait == min(wait * 2, g["POLL_NO_WIFI_MAX"]), "... and the check still counts as offline, so the checks keep backing off")
pet.checked(spot("aa:bb"))
check(len(pet.bag) == 1, "the same place again: no second sniff, no credit spent")
pet.checked(spot("cc:dd"))
check(len(pet.bag) == 2, "somewhere else: another")
pet.checked([])
check(len(pet.bag) == 2, "no scan, nothing kept")
pet.wake(Clock.t)
pet.checked(spot("ee:ff"))
check(len(pet.bag) == 2, "awake, no bag write: a lit screen must not stall (the next check takes it)")
pet.sleep(); pet.flush_due = False
pet.checked(spot("ee:ff"))
check(len(pet.bag) == 3, "... and asleep it does")
# away all day with sniffs in the bag, looking for home rides the checks' back-off
pet.no_wifi_wait = g["POLL_NO_WIFI_MAX"]
pet.bag_now(Clock.t)
check(clk.ticks_diff(pet.next_bag, Clock.t) >= g["POLL_NO_WIFI_MAX"] * 1000, "offline, the bag looks for home no more often than the checks")
# Sniff pressed while a check scanned: that scan is the child's sniff
pet.wake(Clock.t); pet.asked = True
pet.checked(spot("12:34"))
check(len(pet.bag) == 4 and pet.saying == "Ooh! I'll remember this one.", "Sniff pressed during a check: remembered, not 'can't smell a thing'")
pet.saying, pet.asked = None, False
# home again: the next stretch away starts afresh
pet.answer(pulse.Result(pulse.OK, score=80, ttl=3600))
check(pet.bag_place is None, "reaching a network forgets where the last bagged sniff was")
net.WLAN.connected = True
pet.saying, pet.badge, pet.anim, pet.tour, pet.fact_after = None, None, None, None, None
pet.bag.clear()
# walkies (6 Nov 2026): started and stopped from the menu, so the child sees the lead go on;
# being carried for a long while starts one anyway, and says so when the child next looks
pet.wake(Clock.t); pet.go("face", Clock.t); pet.saying = pet.tour = None
if pet.out is not None:
    pet.home(Clock.t)
pet.seen["walk"] = True
M5._Lcd.calls = []
menu_to("walk")
check("Walkies" in texts(), "the menu offers Walkies")
press("BtnA")
check(pet.out is not None and pet.out.walkies and pet.screen == "face" and pet.anim == "bow" and pet.saying == "Walkies!",
      "front on Walkies: back to its face, a play bow and its lead goes on")
run(5000)
for _ in range(int(outing.HOME_S / 20)):
    pet.tick(Clock.t, (0.0, 0.0, 1.0)); Clock.t += 20000
check(pet.out is not None, "a walkies the child started: two minutes still (a bus stop) doesn't end it")
pet.wake(Clock.t)
M5._Lcd.calls = []
menu_to("walk")
check("Home time" in texts(), "out, the menu offers Home time")
press("BtnA")
check(pet.out is None and pet.screen == "face", "front on Home time: the walk is over")
for _ in range(int(outing.WALKIES_HOME_S / 20) + 5):  # lying on the hall table for a while first
    pet.tick(Clock.t, (0.0, 0.0, 1.0)); Clock.t += 20000
pet.wake(Clock.t); pet.saying = None
menu_to("walk"); press("BtnA")
run(10000)
for _ in range(int(outing.HOME_S / 20) + 2):
    pet.tick(Clock.t, (0.0, 0.0, 1.0)); Clock.t += 20000
check(pet.out is not None, "a walkies started after lying still a long while doesn't end at once")
for _ in range(int(outing.WALKIES_HOME_S / 20) + 2):
    pet.tick(Clock.t, (0.0, 0.0, 1.0)); Clock.t += 20000
check(pet.out is None, "a forgotten walkies ends after %d minutes still" % (outing.WALKIES_HOME_S // 60))
pet.sleep(); pet.flush_due = False
walk_for(60 * 1000, step=200)
check(pet.out is None, "carried for a minute: no walk by itself yet (the child may be about to start one)")
walk_for((outing.SET_OFF_S - 55) * 1000, step=200)
check(pet.out is not None and not pet.out.walkies, "carried for %d minutes: it sets off by itself, as a backstop" % (outing.SET_OFF_S // 60))
pet.go("face", Clock.t)
press("BtnA")
check(pet.awake and pet.saying == "We're out on a walk!" and pet.anim == "hop", "the next look: it shows the walk it started")
pet.saying = None; pet.home(Clock.t); pet.saying = None
# a word about the air, now and then, as it wakes: from its last reading, rationed
pet.home(Clock.t) if pet.out is not None else None
pet.saying = pet.tour = None; pet.go("face", Clock.t)
pet.last_ok, pet.score_before, pet.remarked_at, pet.remarks = (85, Clock.t), None, None, 0
pet.sleep(); pet.flush_due = False
press("BtnA")
check(pet.awake and pet.saying in reactions.REMARKS[0][2], "woken by a button: a word about the air (%s)" % pet.saying)
run(10000)
pet.sleep(); pet.flush_due = False
press("BtnA")
check(pet.saying is None, "woken again soon after: nothing, so it stays a surprise (%s)" % pet.saying)
pet.remarked_at = Clock.t - g["REMARK_GAP_S"] * 1000 - 1
pet.remarks = g["REMARKS_PER_DAY"]
pet.sleep(); press("BtnA")
check(pet.saying is None, "... and no more than %d a day" % g["REMARKS_PER_DAY"])
pet.saying = None
# a change in the air is said once; then the band's lines
pet.last_ok, pet.score_before, pet.remarked_at, pet.remarks = (75, Clock.t), 55, None, 0
pet.sleep(); pet.flush_due = False; press("BtnA")
check(pet.saying == "The air's got better!" and pet.score_before is None, "a real change: said once, then forgotten")
pet.saying = None
# copycat: it says it back, squeaky, then deep
import struct as _st
def sound(parts):
    out = bytearray()
    for ms, amp in parts:
        n = 16000 * ms // 1000
        out += _st.pack("<%dh" % n, *[(amp if (i // 8) % 2 else -amp) for i in range(n)])
    return bytes(out)
pet.wake(Clock.t)
if not pet.voice.muted:
    pet.voice.toggle_mute()
menu_to("copycat")
press("BtnA")
check(pet.screen == "face" and pet.saying == "Turn my sound on first!" and pet.copy is None, "copycat with its sound off: it asks for it on first")
run(5000)
pet.voice.toggle_mute()
M5._Mic.audio = sound([(400, 32000), (800, 100), (600, 5000), (800, 100)])
M5._Mic.power = []; M5._Speaker.raws = []
menu_to("copycat")
press("BtnA")
check(pet.copy is not None and pet.copy["pcm"] is None and M5._Mic.power[:1] == ["begin"], "copycat: it listens, the whole while")
run(copycat.LISTEN_MS + 200)
check(M5._Mic.power[-1:] == ["end"] and M5._Speaker.raws and M5._Speaker.raws[-1][1] == int(16000 * copycat.VOICES[0][0]),
      "... then says it back, squeaky (%s)" % (M5._Speaker.raws[-1][1] if M5._Speaker.raws else None))
check(pet.saying == copycat.VOICES[0][1] and pet.copy["buf"] is None, "... with its words, and the raw recording gone")
press("BtnA")
check(M5._Speaker.raws[-1][1] == int(16000 * copycat.VOICES[1][0]) and pet.saying == copycat.VOICES[1][1], "front again: the deep voice")
press("BtnB")
check(pet.copy is None and pet.screen == "menu" and "stop" in M5._Speaker.power, "the side button ends it: the playback stops and what it heard is gone")
press("BtnB", hold=True); menu_to("copycat"); press("BtnA")
n = len(M5._Speaker.tones) + len(M5._Speaker.raws)
pet.voice.say("chirp", pet.voice.CHIRP)
check(pet.voice.listening and len(M5._Speaker.tones) + len(M5._Speaker.raws) == n, "while it listens, no other sound (the speaker shares the microphone's line)")
run(copycat.LISTEN_MS + 200)
check(not pet.voice.listening, "... and its voice is back once it has heard")
press("BtnB")
M5._Mic.audio = sound([(2600, 100)])
press("BtnB", hold=True); menu_to("copycat"); press("BtnA"); run(copycat.LISTEN_MS + 200)
check(pet.copy is None and pet.saying == "I didn't hear anything.", "nothing said: it says it heard nothing")
pet.saying = None
pet.voice.toggle_mute()
# its new animations (7 Nov 2026): what the face is drawn with
drawn = []
_face = sf.face
arts = []
def _record(mood, pose="base", *a, **k):
    drawn.append(pose)
    arts.append((pose, k.get("art"), k.get("speech")))
    return _face(mood, pose, *a, **k)
sf.face = _record
def poses_for(ms):
    del drawn[:]
    run(ms)
    return set(drawn)
pet.wake(Clock.t); pet.go("face", Clock.t); pet.saying = pet.tour = None; pet.anim = None
if pet.voice.muted:
    pet.voice.toggle_mute()
# copycat: its head tilts while it listens
M5._Mic.audio = b""
menu_to("copycat"); press("BtnA")
check(pet.anim == "tilt" and {"tilt_l", "tilt_r"} <= poses_for(1500), "listening for copycat, its head tilts one way and the other")
run(copycat.LISTEN_MS)
check(pet.anim != "tilt", "... until it has heard")
run(5000); pet.saying = None
# zoomies in really clean air; a shake after poor air
for score, anim, frames in ((92, "zoom", {"zoom_l", "zoom_up", "zoom_r"}), (30, "shake", {"shake_l", "shake_r"})):
    pet.sniff_ready = Clock.t; pet.saying = None; pet.anim = None
    requests2.queue.append(requests2.Resp(200, {"score": score, "ttl": 3600}))
    press("BtnA")
    got = poses_for(800)
    check(frames <= got, "a sniff of %d: %s (%s)" % (score, anim, sorted(got)))
    run(5000); pet.saying = None
# walkies: a play bow, then the hop
if pet.out is not None:
    pet.home(Clock.t)
pet.saying = None
menu_to("walk"); press("BtnA")
got = poses_for(1200)
check(pet.out is not None and {"bow_up", "bow_dn"} <= got and ("hop_up" in got or "hop_dn" in got), "walkies: a play bow, then up it hops (%s)" % sorted(got))
pet.home(Clock.t); run(5000); pet.saying = None; pet.anim = None
# a long cuddle: paws up for a belly rub
pet.wake(Clock.t); pet.last_touch = Clock.t
del drawn[:]
for i in range(int((g["BELLY_FRAMES"] + 30) * g["FRAME_MS"] / 20)):   # (the cuddle itself takes a couple of seconds to start)
    pet.tick(Clock.t, (0.0, 0.0, 1.015 if i % 2 else 0.985)); Clock.t += 20
check({"belly_l", "belly_r"} <= set(drawn), "cuddled for a while: paws up for a belly rub")
# Tricks: every animation in turn, named
pet.wake(Clock.t); pet.saying = None; pet.anim = None
menu_to("tricks")
check("Tricks" in texts() and "Details" in texts(), "the menu reaches Tricks, with Details below it")
M5._Lcd.calls = []
while g["MENU"][pet.menu_at] != "back":
    press("BtnB")
check("Back" in texts() and not any(t.startswith("Sound") for t in texts()[-12:]), "at Back the menu has scrolled: Sound is out of view")
press("BtnB", hold=True); menu_to("tricks")
del drawn[:]; del arts[:]
press("BtnA")
for i in range(int(len(g["TRICK_FRAMES"]) * g["FRAME_MS"] / 20) + 30):   # watched in a calm hand, which would be a cuddle
    pet.tick(Clock.t, (0.0, 0.0, 1.015 if i % 2 else 0.985)); Clock.t += 20
seen = set(drawn)
check(all(a == "thriving" for p, a, _ in arts if p.startswith("zoom")) and all(a == "panting" for p, a, _ in arts if p.startswith("shake")),
      "Tricks borrows the thriving pictures for zoomies and the panting ones for the shake")
check({"Head tilt", "Zoomies!", "Play bow", "Belly rub", "Shake it off"} <= set(sp for _, _, sp in arts), "... each named in its bubble")
want = {"tilt_l", "tilt_r", "zoom_l", "zoom_up", "zoom_r", "bow_up", "bow_dn", "belly_l", "belly_r", "shake_l", "shake_r"}
check(want <= seen and pet.anim != "tricks", "front on Tricks, held in a calm hand: every new animation, one after another, then done (missing %s)" % sorted(want - seen))
pet.sniff_ready = Clock.t; n_calls = len(requests2.calls)
menu_to("tricks"); press("BtnA")
names = [g["TRICK_FRAMES"][pet.frame][0]]
for _ in range(len(g["TRICKS"]) - 1):
    press("BtnA"); names.append(g["TRICK_FRAMES"][pet.frame][0])
check(names == [t[0] for t in g["TRICKS"]] and len(requests2.calls) == n_calls, "a front press during Tricks skips to the next trick, and never sniffs: %s" % names)
press("BtnA")
check(pet.anim != "tricks" and len(requests2.calls) == n_calls, "... and on the last one, ends it")
sf.face = _face
# every pose an animation can reach is in that mood's pack (the fallback to base would hide a gap)
import json as _js
def pack_names(mood):
    with open("/w/sprites_stick/%s.pack" % mood, "rb") as f:
        f.read(4); n = int.from_bytes(f.read(4), "big")
        return set(_js.loads(f.read(n)))
for mood in ("thriving", "happy", "sleepy", "panting"):
    have = pack_names(mood)
    want = {"tilt_l", "tilt_r", "bow_up", "bow_dn", "belly_l", "belly_r"} | ({"zoom_l", "zoom_up", "zoom_r"} if mood == "thriving" else set()) \
        | ({"shake_l", "shake_r"} if mood == "panting" else set())
    check(want <= have, "%s's pack has every pose its animations show: missing %s" % (mood, sorted(want - have)))
check(sf.band(g["ZOOM_SCORE"])[0] == sf.band(99)[0] and g["SHAKE_SCORE"] <= 40, "zoomies only in the thriving band, the shake only below sleepy")
pet.voice.toggle_mute()
run(3000); pet.anim = None

# DEMO_TRIP: an outing ends with a made-up trip, scored, so coming home can be tried indoors
pet.bag.clear()
filed = sum(d[1] for d in pet.hist.days.values())
pet.cfg["demo_trip"] = True
pet.wake(Clock.t); pet.go("face", Clock.t)
pet.set_off(Clock.t, walkies=True)
pet.saying, pet.tour, pet.anim = None, None, None
pet.home(Clock.t)
check(len(pet.bag) == len(g["DEMO_SCORES"]) and pet.bag.ready() and pet.home_news, "demo trip: home time leaves a scored bag, and it has news")
check(pet.saying == "What a trip! Press to see what I found!", "... and if it's on show it points at it: %s" % pet.saying)
for opener in ("What a trip!", "We're home!"):
    for end in (" Press to see what I found!", " Press to see how it was!"):
        check(len(sf.wrap(opener + end, 13)) <= 3, "%r fits its bubble" % (opener + end))
check([v for _, v in pet.bag.trip()] == list(g["DEMO_SCORES"]) and pet.bag.summary()[3], "... the demo's scores in order, with a find or two")
check(sum(d[1] for d in pet.hist.days.values()) == filed + len(g["DEMO_SCORES"]), "... and in today's history")
pet.flush_logs()
check(len(outing.Bag(pet.bag.path)) == len(g["DEMO_SCORES"]) and not pet.bag.dirty, "... written once, with the logs")
pet.cfg["demo_trip"] = False
pet.bag.clear()
pet.set_off(Clock.t, walkies=True); pet.home(Clock.t)
check(len(pet.bag) == 0, "without it, home time adds nothing")
# ---- start fresh: both buttons, a confirm, and it forgets the family ----
# every file it writes is forgotten (paths the test moved to /tmp mapped back)
moved = {pulse.STATE_PATH: "/flash/pompom_state.json", history.PATH: "/flash/pompom_history.json",
         walk.SHELF_PATH: "/flash/pompom_finds.json", facts.BOOK_PATH: "/flash/pompom_facts.json",
         settings.PATH: "/flash/pompom_settings.json", reactions.PREFS_PATH: "/flash/pompom_prefs.json",
         outing.BAG_PATH: "/flash/pompom_bag.log", outing.OLD_BAG_PATH: "/flash/pompom_bag.json"}
forgets = set(moved.get(p, p) for p in g["FORGET"])
written = set()
for name in os.listdir("/w"):
    if name.endswith(".py"):
        for chunk in open("/w/" + name).read().split('"/flash/pompom_')[1:]:
            written.add("/flash/pompom_" + chunk.split('"')[0])     # MicroPython's re has no findall
check(written and written <= forgets, "start fresh forgets every file it writes: missing %s" % sorted(written - forgets))
check("/flash/config.py" in forgets, "... and config.py, which beats saved settings and holds a maker's home")
check(g["FORGET"].index("/flash/config.py") < 2 and g["FORGET"].index(settings.PATH) < 4 and g["FORGET"].index(pulse.STATE_PATH) < 4,
      "... credentials first, so switched off part-way it comes back unpaired")
check(outing.BAG_PATH + ".new" in g["FORGET"] and history.PATH + ".tmp" in g["FORGET"], "... and a rewrite a power cut left behind")
class FakeNVS:
    def __init__(self): self.erased, self.committed = [], False
    def erase_key(self, k):
        self.erased.append(k)
        if k == "pswd0": raise OSError("not set")
    def commit(self): self.committed = True
gone, nvs = [], FakeNVS()
def fake_remove(p):
    if p.endswith("secrets.py"): raise OSError("no such file")
    gone.append(p)
check(g["forget_everything"](fake_remove, nvs) == len(g["FORGET"]) - 1 and "/flash/secrets.py" not in gone, "a missing file is skipped")
check(nvs.erased == ["ssid0", "pswd0"] and nvs.committed, "... and UIFlow's saved Wi-Fi is cleared")
# on the stick
wiped, resets = [], []
g["forget_everything"] = lambda: wiped.append(1) or 0
mstub.reset = lambda: resets.append(1)
pet.saying, pet.tour, pet.anim, pet.asked = None, None, None, False
pet.go("face", Clock.t)
def both(ms):
    M5.BtnA.down = M5.BtnB.down = True
    run(ms)
    M5.BtnA.down = M5.BtnB.down = False
    run(60)
both(2000)
check(pet.screen == "face" and not pet.asked, "both held briefly: not a sniff, not the menu, nothing")
both(stick_input.BOTH_MS + 200)
check(pet.screen == "forget" and "Start fresh?" in texts(), "both held for ten seconds: \"Start fresh?\"")
press("BtnB")
check(pet.screen == "face" and not wiped, "the side button says no")
both(stick_input.BOTH_MS + 200)
run(g["FORGET_CANCEL_MS"] + 100)
check(pet.screen == "face" and not wiped, "left alone, it's a no")
both(stick_input.BOTH_MS + 200)
press("BtnA", hold=True)
check(pet.screen == "forget" and not wiped and pet.forget_step == 0, "a short hold of the front button isn't enough, and the bar empties")
M5.BtnA.down = True
run(g["FORGET_HOLD_MS"] // 2)
check(pet.forget_step in (4, 5) and not wiped, "held, the bar fills")
run(g["FORGET_HOLD_MS"] // 2 + 100)
M5.BtnA.down = False
check(wiped and resets, "held for three seconds: it forgets and restarts")
# asleep, or in setup, both buttons still ask
pet.screen = "face"; wiped.clear()
pet.sleep()
both(stick_input.BOTH_MS + 200)
check(pet.awake and pet.screen == "forget", "asleep, both buttons wake it onto \"Start fresh?\"")
press("BtnB")
pet.open_setup()
both(stick_input.BOTH_MS + 200)
check(pet.portal is None and pet.screen == "forget", "in setup too: it closes and asks")
press("BtnB")
check(pet.portal is not None and pet.screen == "face", "... and a no goes back to setup, not to a face with no QR")
pet.close_setup()
can = pet.can_poll
pet.can_poll = False
both(stick_input.BOTH_MS + 200)
run(g["FORGET_CANCEL_MS"] + 100)
check(pet.portal is not None, "not set up, a no always ends on the setup QR")
pet.close_setup(); pet.can_poll = can
# a setup that failed after joining a network restarts it, to come back to setup (20 Dec 2026)
import setup as setup_mod
setup_mod.AGAIN_PATH = "/tmp/stick_setup_again"
pet.open_setup()
resets[:] = []              # machine.reset is the recorder set up for Start fresh above
pet.portal.restart = True
run(100)
check(resets and setup_mod.asked_again(), "a failed setup that joined a network restarts it, leaving a note to open setup again")
pet.close_setup()
# ---- a start-up that breaks: logged, restarted a few times, then said on the screen ----
class Stop(Exception): pass
def stop(*a): raise Stop()
mem = [b""]
def rtc_memory(self, data=None):
    if data is None: return mem[0]
    mem[0] = data
mstub.RTC.memory = rtc_memory
dogs = []
class FakeWDT:
    def __init__(self, timeout): dogs.append(timeout)
    def feed(self): pass
mstub.WDT = FakeWDT
mstub.reset = stop
class FakeDay:
    def __init__(self): self.lines = []
    def note(self, *a): self.lines.append(a)
day = FakeDay()
check(g["watchdog"](g["WDT_MS"]) is not None and dogs == [g["WDT_MS"]], "the watchdog is set from the loop's time")
check(g["start_tries"]() == 0, "no failed starts to begin with")
for n in range(1, g["START_TRIES"] + 1):
    try:
        g["start_failed"](ValueError("boom"), day)
        check(False, "a failed start restarts it")
    except Stop:
        pass
check(g["start_tries"]() == g["START_TRIES"] and len(day.lines) == g["START_TRIES"] and day.lines[0][0] == "error"
      and "boom" in day.lines[0][1], "each failed start is logged and restarts it, counted: %s" % day.lines[:1])
start_tries_before = g["start_tries"]()
g["start_tries"](0)
try:
    g["start_failed"](ValueError("early"), None)
except Stop:
    pass
check("early" in open("/tmp/stick_day.log").read() and g["start_tries"]() == 1, "broken before the day log was opened, it still logs and restarts")
g["start_tries"](start_tries_before)
real_sleep = clk.sleep_ms
clk.sleep_ms = stop
M5._Lcd.calls = []
try:
    g["start_failed"](ValueError("boom"), day)
except Stop:
    pass
clk.sleep_ms = real_sleep
check(g["start_tries"]() == 0 and dogs[-1] == g["WDT_PARKED_MS"] and "I'm stuck" in texts(),
      "after %d in a row it stops restarting, says so, and tries again in an hour" % g["START_TRIES"])
print("all stick tests passed")
