# Drives pompom.py's main loop against the stubs, without a device. Two boots:
#   1. the maker flow — a token baked into config.py, first poll lands a score;
#   2. QR pairing switched on with no token — QR up, adopted on the second poll.
# Catches the NameError-shaped bugs a syntax check can't.
import sys, os
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import M5, requests2, pulse, history, time
pulse.STATE_PATH = "/tmp/pompom_state.json"
pulse.BACKGROUND = False            # no threads in tests: blocking work runs inline
history.PATH = "/tmp/pompom_history_loop.json"

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

def boot(g, ticks):
    for path in (pulse.STATE_PATH, history.PATH, g["LAST_PATH"]):
        try: os.remove(path)
        except OSError: pass
    M5._Lcd.calls = []; requests2.calls = []; M5._Speaker.tones = []
    M5.ticks_left = ticks; M5.tick = 0
    try:
        g["main"]()
    except M5.StopLoop:
        pass
    return [c[0] for c in M5._Lcd.calls]

src = open("/w/pompom.py").read().replace("\nmain()\n", "\n")
g = {"__name__": "pompom"}
exec(src, g)
g["LAST_PATH"] = "/tmp/pompom_last_loop.json"
g["SEEN_PATH"] = "/tmp/pompom_seen_loop.json"
import facts
facts.BOOK_PATH = "/tmp/pompom_facts_loop.json"
open(g["SEEN_PATH"], "w").write('{"walk": true}')     # the child has had their first walk, unless a test says otherwise
g["POLL_UNPAIRED"] = 0

# 1. maker flow: token from config.py
requests2.queue.append(requests2.Resp(200, {"score": 15, "ttl": 3600}))
names = boot(g, 3)
check("drawQR" not in names, "with a baked-in token there is no QR")
check("fillEllipse" in names, "face drawn")
check(len(requests2.calls) == 1, "polled once")
check(requests2.calls[0][2]["Authorization"] == "Bearer aapk_tst_stub_token", "bearer is the baked-in token")
check(("drawString", "Poorly", 19, 10, "Montserrat18") in M5._Lcd.calls, "first reading of 15 shows Poorly")
# the readout's pill ends at x = 312: stub text is 6 px a character, so 36 + 22 wide, text inset 11
check(("drawString", "AQ 15", 312 - 52 + 11, 10, "Montserrat18") in M5._Lcd.calls, "score readout sits against the right edge")
check(("fillRoundRect", 312 - 52, 8, 52, 24, 12, 0xFF1A1A) in M5._Lcd.calls, "... in a red capsule, because 15 is very poor air")
check("push" in names, "frames are composed off-screen and pushed")
boot_notes = [c for c in M5._Lcd.calls if c[0] == "drawString" and c[1] in g["BOOT_LINES"]]
check(len(boot_notes) == 1, "one start-up line shown: %s" % (boot_notes[0][1] if boot_notes else None))
check(M5._Speaker.volume == 96, "speaker volume set")

# 1a. its mood is the band of the reading, always: the dog and the number agree
for score, label in ((92, "Thriving"), (63, "Happy"), (59, "Sleepy"), (40, "Sleepy"), (39, "Panting"), (19, "Poorly")):
    requests2.queue.append(requests2.Resp(200, {"score": score, "ttl": 3600}))
    boot(g, 6)
    texts = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
    check("AQ %d" % score in texts and label in texts, "AQ %d shows a %s dog" % (score, label))
# ... and it wakes up as it was: the last real reading is remembered across a restart
requests2.queue.append(requests2.Resp(200, {"score": 25, "ttl": 3600}))
boot(g, 6)
M5._Lcd.calls = []; M5.ticks_left = 0; M5.tick = 0
try:
    g["main"]()                    # a restart, with the remembered reading left in place
except M5.StopLoop:
    pass
first = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"][0]
check(first == "Panting", "it wakes as it was at the last check, before any new reading: %s" % first)

# 1b. a pat: touch down on tick 1, up on tick 2 -> tail wag + chirp (it's Poorly, so a sigh)
def script(t):
    M5._Touch.count = 1 if t == 1 else 0
M5.on_tick = script
requests2.queue.append(requests2.Resp(200, {"score": 90, "ttl": 3600}))
names = boot(g, 40)          # the wag follows a beat after the finger lifts
M5.on_tick = None
check(len(M5._Speaker.tones) >= 2 and M5._Speaker.tones[0] == (1319, 70), "a tap on a well AirPet chirps: %s" % M5._Speaker.tones[:2])
check(("fillCircle", 250, 99, 24, 0xdf9a4c) in M5._Lcd.calls and ("fillCircle", 250, 117, 24, 0xdf9a4c) in M5._Lcd.calls, "... and wags its tail up and down")
M5._Touch.count = 0

# 1c. three quick taps: the details screen, with the credit balance fetched; a tap closes it
def script(t):
    M5._Touch.count = 1 if t in (8, 10, 12, 26) else 0      # after the first poll has settled
M5.on_tick = script
requests2.gets = []
requests2.queue.append(requests2.Resp(200, {"score": 90, "ttl": 3600}))
names = boot(g, 64)
M5.on_tick = None; M5._Touch.count = 0
texts = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
check("AirPet" in texts and "Battery" in texts and "87%, 3.91 V, on battery" in texts, "triple tap opens the details screen")
check("test-net, signal -60 dBm" in texts and "from 2 Wi-Fi networks" in texts, "... with Wi-Fi and how it was located")
check("412 of 1000 left" in texts and requests2.gets[0][0].endswith("/v1/quota"), "... and the credit balance, fetched free")
check(("fillCircle", 250, 99, 24, 0xdf9a4c) not in M5._Lcd.calls, "... and no pat: three taps are not a stroke")
after = [c for c in M5._Lcd.calls]
last_status = max(i for i, c in enumerate(after) if c[0] == "drawString" and c[1] == "AirPet")
check(any(c[0] == "drawString" and c[1] == "Thriving" for c in after[last_status:]), "a tap puts it away and it's back")
check(("fillCircle", 250, 99, 24, 0xdf9a4c) not in after[last_status:], "... and that closing tap is not also a pat")

# 1c2. the sound button on the top line mutes it; the details screen has no sound button
def script(t):
    M5._Touch.count = 1 if t == 10 else 0
    M5._Touch.x, M5._Touch.y = (27, 121) if t == 10 else (160, 150)
M5.on_tick = script
requests2.queue.append(requests2.Resp(200, {"score": 71, "ttl": 3600}))
names = boot(g, 70)
M5.on_tick = None; M5._Touch.count = 0
red = [i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawLine" and c[-1] == 0xE0362C]
check(red, "tapping the sound button on the top line mutes it: a red line through the speaker")
check(any(c[0] == "drawCircle" for c in M5._Lcd.calls[:red[0]]) and not any(c[0] == "drawCircle" for c in M5._Lcd.calls[red[0]:]), "... which had sound waves before, and none after")
check(("fillCircle", 250, 99, 24, 0xdf9a4c) not in M5._Lcd.calls, "... and the tap was not a pat")

# 1c3. the Sniff button: an immediate poll and a verdict about this place; pressed again
# straight away it sniffs and says the same, and no credit is spent
def script(t):
    M5._Touch.count = 1 if t in (10, 60) else 0
    M5._Touch.x, M5._Touch.y = (27, 213) if t in (10, 60) else (160, 120)
M5.on_tick = script
requests2.calls = []
requests2.queue.append(requests2.Resp(200, {"score": 55, "ttl": 3600}))     # the boot poll
requests2.queue.append(requests2.Resp(200, {"score": 91, "ttl": 3600}))     # the child's sniff
names = boot(g, 160)
M5.on_tick = None; M5._Touch.count = 0; M5._Touch.x, M5._Touch.y = 160, 120
said = [c[1] for c in M5._Lcd.calls if c[0] == "drawCenterString"]
sx, sy, sr = 27, 213, 19
fills = [c[4] for c in M5._Lcd.calls if c[0] == "fillCircle" and c[1:4] == (sx, sy, sr)]
check(len(requests2.calls) == 2, "pressing Sniff polls at once, without waiting for the next scheduled check: %d" % len(requests2.calls))
check("Ooh, much fresher!" in said, "... and it says what it found, compared with before: %s" % [s for s in said if s][:4])
check(0xF28C28 in fills and 0xC96A12 in fills, "the button shows ready, then dimmed while it sniffs")
check(said.count("Ooh, much fresher!") >= 2 and len(requests2.calls) == 2, "asked again straight away: it sniffs and says the same again, and no credit is spent")
check("Catching my breath..." not in said, "... and there is no 'catching my breath' any more")
check(("fillCircle", 250, 99, 24, 0xdf9a4c) not in M5._Lcd.calls[-400:], "... and pressing the button isn't a pat")

# 1c4. a walk: the paw button, a sniff somewhere new finds something, home, summary, shelf
import network, walk, json
walk.SHELF_PATH = "/tmp/pompom_finds_loop.json"
try: os.remove(walk.SHELF_PATH)
except OSError: pass
home_scan = network.WLAN.scan_result
def script(t):
    taps = {10: (27, 167), 45: (27, 213), 90: (27, 167), 125: (160, 120), 160: (298, 19)}
    M5._Touch.count = 1 if t in taps else 0
    M5._Touch.x, M5._Touch.y = taps.get(t, (160, 120))
    if t == 40:                                   # they've walked round the corner: different networks
        network.WLAN.scan_result = [(b"x", b"\x11\x22\x33\x44\x55\x01", 1, -60, 0, False), (b"y", b"\x11\x22\x33\x44\x55\x02", 6, -66, 0, False)]
M5.on_tick = script
requests2.calls = []
requests2.queue.append(requests2.Resp(200, {"score": 70, "ttl": 3600}))     # the boot poll, at home
requests2.queue.append(requests2.Resp(200, {"score": 72, "ttl": 3600}))     # a sniff on the walk
names = boot(g, 190)
M5.on_tick = None; M5._Touch.count = 0; M5._Touch.x, M5._Touch.y = 160, 120
network.WLAN.scan_result = home_scan
said = [c[1] for c in M5._Lcd.calls if c[0] == "drawCenterString"]
texts = [c[1] for c in M5._Lcd.calls if c[0] in ("drawString", "drawRightString")]
lead = [i for i, c in enumerate(M5._Lcd.calls) if c[0] == "fillCircle" and len(c) > 4 and c[4] == 0xE8546A]
check("Walkies!" in said and lead, "the paw button: it hops, says Walkies!, and its lead goes on")
check(len(requests2.calls) == 2, "on a walk only the sniffs poll: %d requests" % len(requests2.calls))
finds = json.load(open(walk.SHELF_PATH))
check(len(finds) == 1 and list(finds.values()) == [1] and walk.TIERS[list(finds)[0]] <= 1, "a sniff round the corner in good air finds something, and it goes on its shelf: %s" % finds)
key = list(finds)[0]
check(walk.found_words(key, 72) in said, "... and it says what it is: %s" % walk.found_words(key, 72))
check(("fillCircle", 54, 108, 31, 0xffffff) in M5._Lcd.calls, "... holding it up in a bubble")
check("Walk done!" in texts and "Best air" in texts and "72" in said and "x1" in texts, "the house button: home, and the walk is summed up")
done_at = min(i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawString" and c[1] == "Walk done!")
shelf_at = [i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawString" and c[1] == "My finds"]
check(shelf_at and shelf_at[0] > done_at and "1 of 12" in texts, "a tap on the summary opens its shelf")
check(any(c[0] == "drawString" and c[1] == "Happy" for c in M5._Lcd.calls[shelf_at[-1]:]), "... and a tap on the shelf's X comes back to its face")
check(not any(i > shelf_at[-1] for i in lead), "... with its lead off again")
check(("fillCircle", 250, 99, 24, 0xdf9a4c) not in M5._Lcd.calls[done_at:], "... and none of those taps was a pat")
os.remove(walk.SHELF_PATH)

# 1c4b. the child's very first walk: it explains, a word at a time, a page per tap, once only
os.remove(g["SEEN_PATH"])
def script(t):
    M5._Touch.count = 1 if t in (10, 40, 70, 100, 130, 160, 190) else 0
    M5._Touch.x, M5._Touch.y = (27, 167) if t == 10 else (160, 120)
M5.on_tick = script
requests2.calls = []
requests2.queue.append(requests2.Resp(200, {"score": 70, "ttl": 3600}))
names = boot(g, 250)
M5.on_tick = None; M5._Touch.count = 0; M5._Touch.x, M5._Touch.y = 160, 120
words = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
check(words.count("Walkies!") > words.count("minutes.") >= 1, "the child's first walk: it explains, and the words arrive one after another (first word drawn %d times, last %d)" % (words.count("Walkies!"), words.count("minutes.")))
check("treasure." in words and "home." in words, "... a tap turns each page, through to the last")
check(json.load(open(g["SEEN_PATH"])) == {"walk": True}, "... and it's remembered that the child has been told")
hearts = [c for c in M5._Lcd.calls if c[0] == "fillTriangle" and c[1] < 100 and c[2] < 200 and c[-1] != 0xffffff]
check(len(requests2.calls) == 1 and not hearts, "... and none of those taps was a sniff or a pat")
last_page = max(i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawString" and c[1] == "home.")
check(any(c[0] == "fillCircle" and len(c) > 4 and c[4] == 0xE8546A for c in M5._Lcd.calls[last_page + 40:]), "... then the walk carries on, lead and all")
def script(t):
    M5._Touch.count = 1 if t == 10 else 0
    M5._Touch.x, M5._Touch.y = (27, 167) if t == 10 else (160, 120)
M5.on_tick = script
requests2.queue.append(requests2.Resp(200, {"score": 70, "ttl": 3600}))
names = boot(g, 60)
M5.on_tick = None; M5._Touch.count = 0; M5._Touch.x, M5._Touch.y = 160, 120
words = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
check("treasure." not in words and "trot" not in words, "the next walk starts without the explanation")

# 1c4c. the details screen's Reset tips button brings the explanation back
def script(t):
    M5._Touch.count = 1 if t in (8, 10, 12, 38, 68) else 0
    M5._Touch.x, M5._Touch.y = (256, 16) if t == 38 else (160, 150)
M5.on_tick = script
requests2.queue.append(requests2.Resp(200, {"score": 70, "ttl": 3600}))
names = boot(g, 100)
M5.on_tick = None; M5._Touch.count = 0; M5._Touch.x, M5._Touch.y = 160, 120
centre = [c[1] for c in M5._Lcd.calls if c[0] == "drawCenterString"]
check("Reset tips" in centre and "Tips ready" in centre, "the details screen offers to reset the tips, and says when they're ready again")
check(json.load(open(g["SEEN_PATH"])) == {}, "... and the first-time flag is cleared")
check(not [c for c in M5._Lcd.calls if c[0] == "drawLine" and c[-1] == 0xE0362C], "... and it is not muted by it")
open(g["SEEN_PATH"], "w").write('{"walk": true}')

# 1c4d. an air fact follows its verdict; it goes in its book; the book says it again
try: os.remove(facts.BOOK_PATH)
except OSError: pass
g["SPEECH_FOR"] = 0                         # its verdict is soon said
def script(t):
    taps = {10: (27, 213), 70: (160, 120), 100: (160, 120), 130: (160, 120), 160: (160, 120), 190: (293, 167), 220: (200, 105), 250: (60, 105)}
    M5._Touch.count = 1 if t in taps else 0
    M5._Touch.x, M5._Touch.y = taps.get(t, (160, 120))
M5.on_tick = script
requests2.calls = []
requests2.queue.append(requests2.Resp(200, {"score": 55, "ttl": 3600}))     # the boot poll
requests2.queue.append(requests2.Resp(200, {"score": 91, "ttl": 3600}))     # the child's sniff: much better
names = boot(g, 280)
M5.on_tick = None; M5._Touch.count = 0; M5._Touch.x, M5._Touch.y = 160, 120
g["SPEECH_FOR"] = 4
words = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
said = [c[1] for c in M5._Lcd.calls if c[0] == "drawCenterString"]
check("Ooh, much fresher!" in said, "the child's sniff gets its verdict first")
verdict_at = min(i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawCenterString" and c[1] == "Ooh, much fresher!")
fact_at = [i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawString" and c[1] == "changes"]
check(fact_at and fact_at[0] > verdict_at, "... and then a fact that fits: the air has changed, so it says air changes")
check("wash" in words, "... a tap turns to its second page")
check(json.load(open(facts.BOOK_PATH))["heard"] == ["changing"], "... and it goes in its book")
book_at = [i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawString" and c[1] == "My air facts"]
check(book_at and "1 of 12" in [c[1] for c in M5._Lcd.calls if c[0] == "drawRightString"] and "It changes" in words, "the book button opens the book, with that fact named")
check(len(book_at) >= 1 and not any(c[0] == "drawString" and c[1] == "Happy" for c in M5._Lcd.calls[book_at[0]:book_at[0] + 40]), "... a tap on one the child hasn't heard opens nothing")
check(any(c[0] == "drawString" and c[1] == "changes" for c in M5._Lcd.calls[book_at[-1]:]), "... and a tap on the one the child has makes it say it again")
check(len(requests2.calls) == 2 and json.load(open(facts.BOOK_PATH))["today"] == 1, "... without a sniff, and without counting as a new fact")
os.remove(facts.BOOK_PATH)

# 1c4e. the book shuts by its X, not by a stray touch
def script(t):
    taps = {10: (293, 167), 45: (160, 226), 80: (298, 19)}
    M5._Touch.count = 1 if t in taps else 0
    M5._Touch.x, M5._Touch.y = taps.get(t, (160, 120))
M5.on_tick = script
requests2.queue.append(requests2.Resp(200, {"score": 70, "ttl": 3600}))
names = boot(g, 75)
book_at = [i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawString" and c[1] == "My air facts"]
check(book_at and not any(c[0] == "drawString" and c[1] == "Happy" for c in M5._Lcd.calls[book_at[0]:]), "a touch at the foot of the book leaves it open")
requests2.queue.append(requests2.Resp(200, {"score": 70, "ttl": 3600}))
names = boot(g, 120)
M5.on_tick = None; M5._Touch.count = 0; M5._Touch.x, M5._Touch.y = 160, 120
book_at = [i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawString" and c[1] == "My air facts"]
check(book_at and any(c[0] == "drawString" and c[1] == "Happy" for c in M5._Lcd.calls[book_at[-1]:]), "... and a tap on its X shuts it")
try: os.remove(facts.BOOK_PATH)
except OSError: pass

# 1c4f. on the shelf, a tap on a find makes it pop; one not found yet only shivers
walk.SHELF_PATH = "/tmp/pompom_finds_loop.json"
json.dump({"daisy": 2}, open(walk.SHELF_PATH, "w"))
def script(t):
    taps = {10: (293, 213), 45: (46 + 35, 38 + 66 + 29), 80: (46, 68)}      # the shelf; the daisy; the (unfound) pebble
    M5._Touch.count = 1 if t in taps else 0
    M5._Touch.x, M5._Touch.y = taps.get(t, (160, 120))
M5.on_tick = script
requests2.queue.append(requests2.Resp(200, {"score": 70, "ttl": 3600}))
M5._Speaker.tones = []
names = boot(g, 110)
M5.on_tick = None; M5._Touch.count = 0; M5._Touch.x, M5._Touch.y = 160, 120
sparkles = [c for c in M5._Lcd.calls if c[0] == "fillCircle" and c[3] == 2 and c[4] == 0xffd23f]
check(len(sparkles) >= 4, "tapping the daisy: it pops, with sparkles: %d" % len(sparkles))
check(any(t == (1319, 70) for t in M5._Speaker.tones), "... and a sparkly sound")
last_shelf = max(i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawString" and c[1] == "My finds")
last_dog = max(i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawString" and c[1] == "Happy")
check(last_shelf > last_dog, "... and the shelf stays open")
os.remove(walk.SHELF_PATH)

# 1c6. stood on its edge it's a clock: the dial, the ring from the forecast, and flat again
import config as _cfg
_cfg.HOME_LAT, _cfg.HOME_LON = 51.5, -0.1
def script(t):
    M5._Imu.accel = (0.0, -1.0, 0.0) if 10 <= t < 120 else (1.0, 0.0, 0.0) if 120 <= t < 200 else (0.0, 0.0, 1.0)
M5.on_tick = script
requests2.calls = []
requests2.queue.append(requests2.Resp(200, {"score": 70, "ttl": 3600}))
ts0 = 1699999200
for i in range(2):      # today, and tomorrow if the test runs in the afternoon
    requests2.queue.append(requests2.Resp(200, {"location": "Testville", "timestamps": [ts0 + h * 3600 for h in range(24)], "measures": {"clean_air_score": [70] * 24}}))
names = boot(g, 260)
requests2.queue = []
M5.on_tick = None; M5._Imu.accel = (0.0, 0.0, 1.0)
_cfg.HOME_LAT, _cfg.HOME_LON = None, None
check(("setRotation", 2) in M5._Lcd.calls and any(c[0] == "fillCircle" and c[1:4] == (120, 104, 80) for c in M5._Lcd.calls), "turned straight onto a short edge: a portrait clock, without lying flat in between")
texts = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
dial = [i for i, c in enumerate(M5._Lcd.calls) if c[0] == "fillCircle" and c[1:4] == (108, 120, 84)]
check(dial and ("setRotation", 3) in M5._Lcd.calls, "stood on its long edge for a moment: the clock, the right way up (two turns from the usual)")
fc = [c for c in requests2.calls if c[0].endswith("/forecast")]
check(1 <= len(fc) <= 2 and all(c[1]["latitude"] == 51.5 for c in fc) and len(set(c[1]["date"] for c in fc)) == len(fc), "... and the forecast is fetched for home, a day at a time, each once: %s" % [c[1]["date"] for c in fc])
check("Testville" in texts and any(c[1] == "AQ 70" for c in M5._Lcd.calls if c[0] == "drawString"), "... the place and the air now are on the clock")
check(not [c for c in M5._Lcd.calls[dial[0]:] if c[0] == "drawString" and c[1] == "Walkies!"], "... and no walk or pat can start from the clock")
check(any(c[0] == "drawString" and c[1] == "Happy" for c in M5._Lcd.calls[dial[-1]:]) and ("setRotation", 1) in M5._Lcd.calls, "laid flat again: itself, the usual way up")

# 1c5. the shelf button, at home
def script(t):
    M5._Touch.count = 1 if t in (10, 45) else 0
    M5._Touch.x, M5._Touch.y = (293, 213) if t == 10 else (298, 19)
M5.on_tick = script
requests2.queue.append(requests2.Resp(200, {"score": 70, "ttl": 3600}))
names = boot(g, 80)
M5.on_tick = None; M5._Touch.count = 0; M5._Touch.x, M5._Touch.y = 160, 120
texts = [c[1] for c in M5._Lcd.calls if c[0] in ("drawString", "drawRightString")]
shelf_at = [i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawString" and c[1] == "My finds"]
check(shelf_at and "0 of 12" in texts, "the shelf button opens its shelf, empty to begin with")
check(any(c[0] == "drawString" and c[1] == "Happy" for c in M5._Lcd.calls[shelf_at[-1]:]), "... and its X closes it")

# 1d. the chart button opens today's chart; a swipe there moves on; a tap comes back
def script(t):
    M5._Touch.count = 1 if t in (10, 30, 31, 32, 33, 50) else 0
    M5._Touch.x, M5._Touch.y = (293, 121) if t == 10 else ({30: 260, 31: 200, 32: 140, 33: 80}.get(t, 160), 120)
M5.on_tick = script
requests2.queue.append(requests2.Resp(200, {"score": 90, "ttl": 3600}))
names = boot(g, 80)
M5.on_tick = None; M5._Touch.count = 0; M5._Touch.x, M5._Touch.y = 160, 120
texts = [c[1] for c in M5._Lcd.calls if c[0] in ("drawString", "drawCenterString", "drawRightString")]
check("Today" in texts and "average 90" in texts, "the chart button opens the day chart, holding the reading just taken")
check("This week" in texts, "a swipe on the charts moves to this week")
last_chart = max(i for i, c in enumerate(M5._Lcd.calls) if c[0] == "drawString" and c[1] in ("Today", "This week"))
check(any(c[0] == "drawString" and c[1] == "Thriving" for c in M5._Lcd.calls[last_chart:]), "a tap on the chart goes back to its face")
check(("fillCircle", 250, 99, 24, 0xdf9a4c) not in M5._Lcd.calls[last_chart:], "... and is not a pat")

# 1d2. stroking it is petting: hearts and a wagging tail, and no chart opens
def script(t):
    M5._Touch.count = 1 if 10 <= t <= 22 else 0
    M5._Touch.x, M5._Touch.y = (100 + ((t - 10) % 2) * 80, 120)
M5.on_tick = script
requests2.queue.append(requests2.Resp(200, {"score": 90, "ttl": 3600}))
names = boot(g, 130)         # long enough for it to settle after the last stroke
M5.on_tick = None; M5._Touch.count = 0; M5._Touch.x, M5._Touch.y = 160, 120
texts = [c[1] for c in M5._Lcd.calls if c[0] in ("drawString", "drawCenterString")]
ups = [c for c in M5._Lcd.calls if c[:5] == ("fillCircle", 250, 99, 24, 0xdf9a4c)]
downs = [c for c in M5._Lcd.calls if c[:5] == ("fillCircle", 250, 117, 24, 0xdf9a4c)]
hearts = [c for c in M5._Lcd.calls if c[0] == "fillTriangle" and c[1] < 100 and c[2] < 200]
check(len(ups) >= 2 and len(downs) >= 2, "stroking it: its tail wags (%d up, %d down)" % (len(ups), len(downs)))
check(len(hearts) >= 3, "... and hearts stream up beside it")
check("Today" not in texts and "This week" not in texts, "... and a stroke across it no longer opens the charts")
frames_after = [i for i, c in enumerate(M5._Lcd.calls) if c[:5] == ("fillCircle", 250, 99, 24, 0xdf9a4c)]
check(any(c[:5] == ("fillCircle", 250, 108, 24, 0xdf9a4c) for c in M5._Lcd.calls[frames_after[-1]:]), "... and it settles again once the stroking stops")

# 1d3. a tap that lands in the middle of its idle wag is still a pat
import reactions as _R
started = []
real_wag = _R.idle_wag_frames
def spy_wag(draw):
    started.append(M5.tick); return real_wag(draw)
_R.idle_wag_frames = spy_wag
def script(t):
    # press as soon as a wag has begun, for three ticks
    M5._Touch.count = 1 if started and started[0] + 1 <= t <= started[0] + 3 else 0
    M5._Touch.x, M5._Touch.y = 160, 120
M5.on_tick = script
g["jitter"] = lambda ms: 0
requests2.queue.append(requests2.Resp(200, {"score": 90, "ttl": 3600}))
names = boot(g, 420)
M5.on_tick = None; M5._Touch.count = 0
_R.idle_wag_frames = real_wag
check(len(started) >= 1, "(an idle wag began at tick %s)" % (started[:1],))
hearts = [c for c in M5._Lcd.calls if c[0] == "fillTriangle" and c[1] < 100 and c[2] < 200]
check(len(hearts) >= 3, "a tap during the idle wag is not swallowed: it answers with a pat (hearts)")

# 1e. cellular: the modem is brought up as a background job, then the poll travels over it
import fakemodem, modem, network
modem.SETTLE_MS = 0
fakemodem.modem.reset()
fakemodem.modem.replies = [(200, '{"score":66,"ttl":3600}')]
real_config = g["load_config"]
def cellular_config():
    cfg = real_config(); cfg["transport"] = pulse.CELLULAR; return cfg
g["load_config"] = cellular_config
network.WLAN.connected = False; joins = network.WLAN.connect_calls
requests2.calls = []
names = boot(g, 120)
texts = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
check("AQ 66" in texts, "cellular: the score arrives over the modem and is shown")
check(len(requests2.calls) == 0 and network.WLAN.connect_calls == joins, "... with no Wi-Fi request and no attempt to join Wi-Fi")
check(fakemodem.modem.requests[-1] == ("/v1/airquality/score", 3) and "AT+CEREG?" in fakemodem.modem.sent, "... after registering on the mobile network")
first_face = min(i for i, c in enumerate(M5._Lcd.calls) if c[0] == "push")
first_req = M5._Lcd.calls.index(next(c for c in M5._Lcd.calls if c[0] == "drawString" and c[1] == "AQ 66"))
check(first_face < first_req and len([c for c in M5._Lcd.calls[:first_req] if c[0] == "push"]) >= 1, "... and it was on screen before the answer came")
fakemodem.modem.reset(); fakemodem.modem.sim = False
names = boot(g, 60)
texts = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
check("No SIM card" in texts, "cellular with no SIM: it says so")
# cellular asked for, but the modem has been unplugged: it falls back to Wi-Fi
modem.PROBE_TRIES, modem.PROBE_MS = 1, 20
fakemodem.modem.reset(); fakemodem.modem.alive = False
network.WLAN.connected = True; joins = network.WLAN.connect_calls
requests2.calls = []
requests2.queue.append(requests2.Resp(200, {"score": 72, "ttl": 3600}))
names = boot(g, 60)
texts = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
check("AQ 72" in texts and len(requests2.calls) == 1, "cellular with no modem: it falls back to Wi-Fi and still gets a score")
check("Can't find my modem" not in texts, "... without complaining on the main screen, since it's online")
g["load_config"] = real_config; network.WLAN.connected = True

# 1f. pretend air: no network, a score anyway, nothing written down, and the screen says so
pulse.FAKE_DELAY_MS = 0
def fake_config():
    cfg = real_config(); cfg["fake"] = True; cfg["token"] = None; return cfg
g["load_config"] = fake_config
network.WLAN.connected = False; joins = network.WLAN.connect_calls
requests2.calls = []
# its last REAL reading was dreadful; pretend air must neither start from that nor overwrite it
import json as _j
for path in (pulse.STATE_PATH, history.PATH):
    try: os.remove(path)
    except OSError: pass
_j.dump({"score": 9}, open(g["LAST_PATH"], "w"))
M5._Lcd.calls = []; requests2.calls = []; M5._Speaker.tones = []; M5.ticks_left = 40; M5.tick = 0
try:
    g["main"]()
except M5.StopLoop:
    pass
names = [c[0] for c in M5._Lcd.calls]
texts = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
check("AQ %d" % pulse.FAKE_SCORES[0] in texts and "Dummy" in texts, "FAKE_AIR: it shows a score and labels it Dummy")
check("Thriving" in texts and "Poorly" not in texts, "... starting from the pretend score, not from its last real reading")
check(_j.load(open(g["LAST_PATH"]))["score"] == 9, "... and its remembered real reading is left exactly as it was")
os.remove(g["LAST_PATH"])
def exists(path):
    try: os.stat(path); return True
    except OSError: return False
check(not exists(history.PATH), "... and nothing is saved to its history")
g["load_config"] = real_config; network.WLAN.connected = True

# 2. no token, QR off: setup mode. Its own network, the page, and a parent filling it in
import settings, setup, socket as sock, network as net
settings.PATH = "/tmp/pompom_settings_loop.json"
try: os.remove(settings.PATH)
except OSError: pass
cfg = g["load_config"]()
cfg["token"] = None; cfg["networks"] = []
g["load_config"] = lambda: cfg
requests2.calls = []; net.ap_calls = []; sock.sent = []; sock.incoming = []
usual_scan = net.WLAN.scan_result
net.WLAN.scan_result = usual_scan + [("Sam\u2019s iPhone".encode("utf-8"), b"\xaa\xbb\xcc\xdd\xee\x03", 11, -80, 0, False)]   # a curly apostrophe: more bytes than characters
names = boot(g, 3)
texts = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
check("drawQR" in names and "Let's get set up" in texts and len(requests2.calls) == 0, "no token and QR off: the setup screen, nothing polled")
check(("config", {"essid": "AirPet", "authmode": 0}) in net.ap_calls and ("hostname", "airpet") in net.ap_calls and (sock.SOCK_STREAM, ("0.0.0.0", 80)) in sock.bound and (sock.SOCK_DGRAM, ("0.0.0.0", 53)) in sock.bound, "... its own open network, a name on it, a web page and a DNS answerer")
qrs = [c[1] for c in M5._Lcd.calls if c[0] == "drawQR"]
check(qrs and all(q.startswith("airtrack://setup/AirPet?h=1&n=") and "Sam%E2%80%99s%20iPhone" in q for q in qrs) and any("http://airtrack" in x for x in texts) and any("pairing code" in x for x in texts), "the screen's QR is the app's setup deep link with the networks it can see, and it gives the other way in (its page, with a code from the app): %s" % qrs[0])
# a phone joins, its connectivity check is sent to the form, and the form is filled in
sock.incoming = [(sock.SOCK_DGRAM, b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07captive\x05apple\x03com\x00\x00\x01\x00\x01", ("192.168.4.2", 5353)),
                 (sock.SOCK_STREAM, b"GET /hotspot-detect.html HTTP/1.1\r\nHost: captive.apple.com\r\n\r\n", ("192.168.4.2", 50000)),
                 (sock.SOCK_STREAM, b"GET / HTTP/1.1\r\nHost: 192.168.4.1\r\n\r\n", ("192.168.4.2", 50001))]
requests2.queue.append(requests2.Resp(201, {"token": "aapk_tst_fresh_token", "scopes": ["aq:read"]}))
requests2.queue.append(requests2.Resp(200, {"score": 77, "ttl": 3600}))
steps = {4: b"GET / HTTP/1.1\r\n\r\n", 5: b"GET /pick?ssid=test-net HTTP/1.1\r\n\r\n",
         6: b"POST /password HTTP/1.1\r\nContent-Length: 10\r\n\r\npw=hunter2",
         10: b"GET / HTTP/1.1\r\n\r\n", 11: b"POST /phone HTTP/1.1\r\nContent-Length: 16\r\n\r\nssid=Sams+iPhone",
         12: b"POST /phone-password HTTP/1.1\r\nContent-Length: 8\r\n\r\npw=pw123",
         14: b"GET / HTTP/1.1\r\n\r\n", 15: b"POST /pair HTTP/1.1\r\nContent-Length: 11\r\n\r\ncode=048213",
         19: b"GET /status HTTP/1.1\r\n\r\n"}
def script(t):
    if t in steps:
        sock.incoming.append((sock.SOCK_STREAM, steps[t], ("192.168.4.2", 50000 + t)))
M5.on_tick = script
M5._Lcd.calls = []; M5.ticks_left = 200; M5.tick = 0
try: g["main"]()
except M5.StopLoop: pass
M5.on_tick = None
dns = [d for k, d in sock.sent if k == sock.SOCK_DGRAM]
check(dns and dns[0][:2] == b"\x12\x34" and dns[0].endswith(bytes([192, 168, 4, 1])), "a DNS question gets its address, whatever the name")
http = [d.decode() for k, d in sock.sent if k == sock.SOCK_STREAM]
for raw in [d for k, d in sock.sent if k == sock.SOCK_STREAM]:
    head, _, body = raw.partition(b"\r\n\r\n")
    declared = int([l for l in head.split(b"\r\n") if l.startswith(b"Content-Length:")][0].split(b":")[1])
    check(declared == len(body), "every reply's Content-Length is its body's length in bytes")
check(http[0].startswith("HTTP/1.0 200") and http[0].count("Success") == 2, "the phone's connectivity check is told all is well, so no sign-in sheet")
check("Which Wi-Fi is yours?" in http[1] and 'ssid=b"' in http[1], "the wizard's first page, with the networks it can see to tap")
check("password for test-net" in http[3] and "Joining test-net" in http[4], "a tapped network, its password, and it joins")
check("Shall I use your phone" in http[5] and "hotspot's password" in http[6] and "pairing code" in http[7] and "pairing code" in http[8], "then the phone's hotspot, its password, and the code; coming back lands on the code")
check(any("Wi-Fi joined!" == c[1] for c in M5._Lcd.calls if c[0] == "drawString") and ("drawQR", "http://10.0.0.2/", 196, 96, 110) in M5._Lcd.calls, "its screen shows a QR of its new address, to carry on from the home Wi-Fi")
redeem = [c for c in requests2.calls if c[0].endswith("/v1/connections/token")]
check(len(redeem) == 1 and redeem[0][1] == {"code": "048213", "name": "AirPet"} and redeem[0][0].startswith("https://api.airawarelabs.com"), "it redeems the code itself, on the real servers")
check(any("Paired!" in h for h in http[9:]), "... and the page says Paired!")
texts = [c[1] for c in M5._Lcd.calls if c[0] == "drawString"]
check("Paired! Hello!" in texts and ("active", False) in net.ap_calls, "the screen says hello and its network closes")
saved = json.load(open(settings.PATH))
check(saved["token"] == "aapk_tst_fresh_token" and [n["ssid"] for n in saved["networks"]] == ["test-net", "Sams iPhone"] and saved["networks"][1]["phone"] and saved["api_base"] == "https://api.airawarelabs.com", "everything the page said is kept on its flash: %s" % [n["ssid"] for n in saved["networks"]])
check(any(c[0].endswith("/score") and c[2]["Authorization"] == "Bearer aapk_tst_fresh_token" for c in requests2.calls) and "AQ 77" in texts, "... and it polls with the new token straight away, and is itself")
# next boot with no config.py at all: the settings file is enough
cfg2 = dict(cfg); cfg2["token"] = None; cfg2["networks"] = []; cfg2["from_file"] = False
def from_settings():
    c = dict(cfg2); s_ = settings.load(); c["token"] = s_["token"]; c["networks"] = s_["networks"]; return c
g["load_config"] = from_settings
requests2.queue.append(requests2.Resp(200, {"score": 70, "ttl": 3600}))
M5._Lcd.calls = []; requests2.calls = []; M5.ticks_left = 4; M5.tick = 0
try: g["main"]()
except M5.StopLoop: pass
check(len(requests2.calls) == 1 and requests2.calls[0][2]["Authorization"] == "Bearer aapk_tst_fresh_token", "next time it starts it's set up: no page, straight to a poll")
net.WLAN.scan_result = usual_scan
os.remove(settings.PATH)

# 3. no token, QR on: QR up, adopted on the second poll
g["QR_PAIRING"] = True
requests2.queue.append(requests2.Resp(401))
requests2.queue.append(requests2.Resp(200, {"score": 82, "ttl": 3600}))
names = boot(g, 6)
check("drawQR" in names, "QR pairing on: boot draws the pairing QR")
qr = [c for c in M5._Lcd.calls if c[0] == "drawQR"][0]
check(qr[1].startswith("airtrack://pair/") and qr[1].endswith("/AirPet"), "QR encodes the pair link: " + qr[1])
check(len(requests2.calls) == 2, "polled twice in six ticks (unpaired wait of 0)")
check("fillEllipse" in names[names.index("drawQR"):], "after adoption the face is drawn")
print("all pompom tests passed")
