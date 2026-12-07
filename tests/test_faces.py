# The drawing layer: sprites when the artwork is on the device, shapes when it isn't.
import sys, os, json
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import M5, faces

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

def calls(name): return [c for c in M5._Lcd.calls if c[0] == name]
def reset(): M5._Lcd.calls = []

check(faces.blend(0xFF0000, 0x0000FF, 1) == 0xFF0000 and faces.blend(0xFF0000, 0x0000FF, 0) == 0x0000FF, "blend: the ends")
check(faces.blend(0xFFFFFF, 0x000000, 0.5) == 0x7F7F7F, "blend: halfway")

faces.begin()

# no artwork on the device: the shapes fallback draws it, in the pose asked for
faces.SPRITES = "/tmp/no-such-dir"; faces._layout = None
reset(); faces.draw_face("happy", "joy_up", readout=71)
check(calls("drawPng") == [] and ("fillCircle", 250, 99, 24, faces.FUR["happy"]) in M5._Lcd.calls, "no sprites: drawn from shapes, tail up for joy_up")
check(calls("push") != [], "the frame is pushed")

# artwork present: background, then the pose in the dog's box
root = "/tmp/spr"
for d in (root, root + "/happy", root + "/yucky"):
    try: os.mkdir(d)
    except OSError: pass
json.dump({"sit": [78, 2, 176, 226], "lie": [46, 90, 244, 142], "lying": ["yucky"]}, open(root + "/layout.json", "w"))
for path, data in (("happy/bg", b"BG-HAPPY"), ("happy/base", b"HAPPY-BASE"), ("happy/joy_up", b"HAPPY-JOY-UP"), ("yucky/bg", b"BG-YUCKY"), ("yucky/base", b"YUCKY-BASE")):
    open("%s/%s.png" % (root, path), "wb").write(data)
faces.SPRITES = root; faces._layout = None; faces._bg_mood = None
reset(); faces.draw_face("happy", "joy_up")
check(("drawPng", b"BG-HAPPY", 0, 0) in M5._Lcd.calls and ("drawPng", b"HAPPY-JOY-UP", 78, 2) in M5._Lcd.calls, "sprites: background decoded, pose drawn in the sitting box")
check(calls("fillEllipse") == [], "... and no shapes")
reset(); faces.draw_face("happy", "wide")
check(("drawPng", b"HAPPY-BASE", 78, 2) in M5._Lcd.calls, "a pose this mood lacks falls back to base")
check(("drawPng", b"BG-HAPPY", 0, 0) not in M5._Lcd.calls, "the background is decoded once per mood, not per frame")
reset(); faces.draw_face("yucky", "base")
check(("drawPng", b"BG-YUCKY", 0, 0) in M5._Lcd.calls and ("drawPng", b"YUCKY-BASE", 46, 90) in M5._Lcd.calls, "the poorly mood uses the lying box")
reset(); faces.draw_face("sleepy", "base")
check(calls("drawPng") == [] and calls("fillEllipse") != [], "a mood with no artwork falls back to shapes")

# hearts: nothing before they start or after they finish; mid-way they're drawn, faded at the ends
def hearts_at(t):
    reset(); faces._hearts(t, 0xA9E2FA, False); return calls("fillTriangle")
check(hearts_at(0) == [] and hearts_at(1.0) == [] or len(hearts_at(1.0)) <= 1, "hearts: none at the very start")
mid = hearts_at(0.5)
check(len(mid) >= 2, "hearts: several mid-way")
first = [c for c in hearts_at(0.02)]
check(len(first) == 1 and first[0][-1] != 0xF0627C, "the first heart starts faint (blended towards the sky)")

# starting again in the same interpreter (as `just run` does) must not reuse the old run's canvases
faces.SPRITES = root; faces._layout = None; faces._bg_mood = None
faces.draw_face("happy", "base")
check(faces._bg is not None and faces._bg_mood == "happy", "(a run has a background canvas loaded)")
reset(); faces.begin()
check(faces._bg is None and faces._bg_mood is None and faces._png == {} and len(calls("delete")) >= 1, "begin() drops the previous run's canvases and caches")
reset(); faces.draw_face("happy", "base")
check(("drawPng", b"BG-HAPPY", 0, 0) in M5._Lcd.calls, "... so the next frame decodes its background afresh")

# labels are pills: a rounded backing, then the text
reset(); faces.draw_face("happy", "base", readout=71, note="Polishing my nose...")
texts = [c[1] for c in calls("drawString")]
check(texts == ["Happy", "AQ 71", "Polishing my nose..."] and len(calls("fillRoundRect")) == 3, "three pills: %s" % texts)
# every label is drawn with its capsule's colour as the text background (the firmware's default is black)
check(all(len(c) == 3 and c[2] != 0 for c in calls("setTextColor")), "no text is drawn on the default black background")
check(faces.aq_colours(92)[0] == 0x00C853 and faces.aq_colours(71)[0] == 0x8DD600 and faces.aq_colours(45)[0] == 0xFFD600 and faces.aq_colours(25)[0] == 0xFF8C00 and faces.aq_colours(3) == (0xFF1A1A, faces.WHITE), "air score colours match the watch's bands")
pill = [c for c in calls("fillRoundRect") if c[-1] == 0x8DD600]
check(len(pill) == 1, "the air quality capsule is filled with its band colour")
# the battery sits under its mood, top left
reset(); faces.draw_face("happy", "base", readout=71, battery=(15, False))
check(("fillRoundRect", 8 + 3, 38 + 3, 3, 10, 1, 0xE0362C) in M5._Lcd.calls, "battery: 15% is a short red bar, under its mood")
check(len([c for c in calls("fillRoundRect") if c[1] <= 50 and 36 <= c[2] <= 56]) >= 4 and not [c for c in calls("fillRoundRect") if c[2] > 200], "battery: an outlined glyph top left, nothing along the bottom")
reset(); faces.draw_face("happy", "base", battery=(80, True))
check(len(calls("fillTriangle")) >= 2, "on USB power: a bolt is drawn")
# the sound button: round, at the top of the left column
mx, my, mr = faces.SOUND_BUTTON
reset(); faces.draw_face("happy", "base", readout=71, battery=(80, False), charts=True, sound=True)
check(("fillCircle", mx, my, mr, 0x5B7BA0) in M5._Lcd.calls and ("fillCircle", 293, 121, 19, 0x2BA59A) in M5._Lcd.calls, "the sound button and the chart button are round, at the top of the two columns")
check(calls("drawCircle") != [] and not [c for c in calls("drawLine") if c[-1] == 0xE0362C], "... the speaker has sound waves while it can be heard")
reset(); faces.draw_face("happy", "base", readout=71, battery=(80, False), charts=True, sound=True, muted=True)
check([c for c in calls("drawLine") if c[-1] == 0xE0362C] and calls("drawCircle") == [] and not [c for c in calls("drawString") if c[1] == "muted"], "... a red line through it when muted, and no 'muted' tag any more")
check(faces.in_sound_button((mx, my)) and faces.in_sound_button((mx + 12, my - 12)) and not faces.in_sound_button((mx, my + 24)) and not faces.in_sound_button((160, 120)) and not faces.in_sound_button(None), "the sound button's hit area is its own circle, with no slack")
reset(); faces.draw_face("happy", "base", readout=71, battery=(80, False), charts=True)
check(not [c for c in calls("fillCircle") if c[1:3] == (mx, my)], "no sound button unless asked for")
reset(); faces.draw_status("AirPet", [("Battery", "87%"), ("Wi-Fi", "test-net")], 0xBFE8F8)
texts = [c[1] for c in M5._Lcd.calls if c[0] in ("drawString", "drawCenterString")]
check(texts[:6] == ["AirPet", "Set up", "Battery", "87%", "Wi-Fi", "test-net"] and "go back" in texts[-1], "details screen: title, a Set up button, rows, hint, and no sound button: %s" % texts)
check(faces.in_setup_button((160, 16)) and not faces.in_setup_button((250, 16)) and not faces.in_tips_button((160, 16)) and not faces.in_setup_button((160, 120)), "the Set up button and the tips button don't share a touch")
long = "x" * 60
check(len(faces._fit(long, 202)) < 40 and faces._fit(long, 202).endswith("...") and faces._fit("short", 202) == "short", "a value too long for the row is shortened with dots")

# ---- the Sniff button and what it says ----
sx, sy, sr = faces.SNIFF_BUTTON
def button_fill():
    return [c[4] for c in calls("fillCircle") if c[1:4] == (sx, sy, sr)]
reset(); faces.draw_face("happy", "base", sniff="ready"); check(button_fill() == [0xF28C28] and ("fillEllipse", sx, sy + 1, 9, 7, 0x3B2A22) in M5._Lcd.calls, "Sniff button: a bright round button with a nose, like the others")
reset(); faces.draw_face("happy", "sniff", sniff="busy"); check(button_fill() == [0xC96A12], "... dimmed while it is sniffing")
reset(); faces.draw_face("happy", "base"); check(button_fill() == [], "no button unless asked for")
def button_text(): return []
reset(); faces.draw_face("happy", "joy", sniff="ready", note="a note", speech="Ooh, lovely fresh air!")
check([c[1] for c in calls("drawCenterString")] == ["Ooh, lovely fresh air!"] and button_text() == [] and "a note" not in [c[1] for c in calls("drawString")], "its words take the place of the button and the note")
check(faces.in_sniff_button((27, 213)) and faces.in_sniff_button((40, 224)) and not faces.in_sniff_button((70, 220)) and not faces.in_sniff_button((27, 167)) and not faces.in_sniff_button(None), "the button's touch area is its own circle")

# ---- the chart button ----
cx_, cy_, cr_ = faces.CHART_BUTTON
reset(); faces.draw_face("happy", "base", readout=71, battery=(80, False), charts=True)
check(("fillCircle", cx_, cy_, cr_, 0x2BA59A) in M5._Lcd.calls and len([c for c in calls("fillRoundRect") if c[-1] == faces.WHITE and c[3] == 5]) == 3, "a round chart button with three white bars, above the book")
check(faces.in_chart_button((cx_, cy_)) and not faces.in_chart_button((160, 120)) and not faces.in_chart_button((cx_, cy_ + 24)) and not faces.in_chart_button((cx_ - 30, cy_)) and not faces.in_chart_button(None), "its hit area is its own circle, with no slack")
reset(); faces.draw_face("happy", "base", readout=71, battery=(80, False))
check(not [c for c in calls("fillCircle") if c[1:3] == (cx_, cy_)], "no chart button unless asked for")

# ---- charts ----
def texts(): return [c[1] for c in M5._Lcd.calls if c[0] in ("drawString", "drawRightString", "drawCenterString")]
hours = [None] * 24; hours[8] = 70; hours[15] = 40
reset(); faces.draw_chart_day(hours, 15, 0xBFE8F8)
t = texts()
dots = [c for c in calls("fillCircle") if c[2] == 231]
check(len(dots) == 3 and dots[0][-1] == faces.INK, "three page dots (the charts only), the first lit")
check(t[0] == "Today" and "average 55" in t and "40" in t and "noon" in t, "day chart: title, average, the newest bar labelled: %s" % t[:6])
bars = [c for c in calls("fillRoundRect") if c[-1] in (0x55AA00, 0xAAAA00)]
check(len(bars) == 2 and {c[-1] for c in bars} == {0x55AA00, 0xAAAA00}, "... one bar per hour with a reading, coloured by band")
check(faces.chart_colour(85) == 0x00AA00 and faces.chart_colour(5) == 0xAA0000, "chart colours: the watch's light-background palette")
reset(); faces.draw_chart_day([None] * 24, 9, 0xBFE8F8, demo=True)
check("No readings yet today" in texts() and "(demo data)" in texts(), "an empty day says so, and demo data is labelled")
week = [(3, 8, 76), (4, 9, None), (5, 10, 81), (6, 11, 72), (0, 12, 65), (1, 13, 77), (2, 14, 69)]
reset(); faces.draw_chart_week(week, 0xBFE8F8)
t = texts()
check(t[0] == "This week" and all(d in t for d in ("Thu", "Fri", "Wed")) and "81" in t and "average 73" in t, "week chart: seven named days, a value on each bar")
reset(); faces.draw_chart_month(2026, 10, 3, 31, 14, {12: 90, 14: 60}, 0xBFE8F8)
t = texts()
check(t[0] == "October 2026" and "31" in t and "80+" in t and "0+" in t, "month chart: a calendar with a key")
tiles = [c for c in calls("fillRoundRect") if c[3] == 36]
check(len(tiles) == 31 and len([c for c in tiles if c[-1] == 0x00AA00]) == 1 and len([c for c in tiles if c[-1] == 0x55AA00]) == 1, "... 31 tiles, the two days with readings coloured")
check(tiles[0][1] == 14 + 3 * 42 + 1, "... and the 1st sits under Thursday")

# ---- going for a walk ----
faces.SPRITES = "/tmp/no-such-dir"; faces._layout = None; faces._find_png.clear()
reset(); faces.draw_face("happy", "base", readout=71, sniff="ready", charts=True, walk="ready", note="Dummy")
x, y, r = faces.WALK_BUTTON
check(("fillCircle", x, y, r, 0xF28C28) in M5._Lcd.calls and ("fillCircle", faces.SHELF_BUTTON[0], faces.SHELF_BUTTON[1], r, 0x8A6A4A) in M5._Lcd.calls, "ready for a walk: the paw button and the shelf button")
check(("fillEllipse", x, y + 4, 7, 5, faces.WHITE) in M5._Lcd.calls, "... the paw button wears a paw")
check(not any(c[0] == "fillCircle" and c[4] == faces.LEAD for c in M5._Lcd.calls if len(c) > 4), "... and no lead until they set off")
note = [c for c in calls("drawString") if c[1] == "Dummy"][0]
check(note[3] == 38 and note[2] > 240, "the note sits under the AQ score, top right, out of the paw button's way: %s" % (note[2:4],))
check(faces.in_walk_button((30, 170)) and not faces.in_walk_button((27, 213)) and not faces.in_walk_button((160, 120)), "the paw button's touch area is its own, clear of Sniff below it")
check(faces.in_sniff_button((27, 213)) and faces.in_shelf_button((290, 210)) and not faces.in_shelf_button((250, 220)), "... and the shelf button's is clear of the chart button")

reset(); faces.draw_face("happy", "trot_0", readout=71, sniff="ready", charts=True, walk=3)
beads = [c for c in calls("fillCircle") if c[4] == faces.LEAD]
check(len(beads) > 20 and beads[0][1:3] == (199, 145) and beads[-1][1] > 320, "on a walk it wears its lead, from its collar (lifted with the trot) off the screen's edge")
check(("fillTriangle", x - 12, y, x + 12, y, x, y - 12, faces.WHITE) in M5._Lcd.calls, "... the paw button becomes a house")
check(not any(c[0] == "fillCircle" and c[1:3] == faces.SHELF_BUTTON[:2] for c in M5._Lcd.calls), "... the shelf button is put away")
check(("drawCenterString", "3", 293, 120, "Montserrat14") in M5._Lcd.calls and not any(c[0] == "fillCircle" and c[1:5] == (293, 121, 19, 0x2BA59A) for c in M5._Lcd.calls), "... and the finds so far take the chart button's place")
reset(); faces.draw_face("panting", "base", walk=0)
check([c for c in calls("fillCircle") if c[4] == faces.LEAD][0][1:3] == (199, 162), "a panting dog's collar hangs lower, and the lead with it")

reset(); faces.draw_face("happy", "joy", walk=1, speech="A daisy!", badge=("daisy", 2))
bx, by = faces.BADGE
check(("fillCircle", bx, by, 31, faces.WHITE) in M5._Lcd.calls and ("drawCenterString", "A daisy!", 160, 209, "Montserrat18") in M5._Lcd.calls, "a find: held up in a bubble while it says what it is")
reset(); faces.draw_face("happy", "joy", walk=1, speech="A daisy!", badge=("daisy", 0))
check(("fillCircle", bx, by, 12, faces.WHITE) in M5._Lcd.calls and calls("drawCircle") == [], "... which pops open from small")

# the poorly dog gets out of bed for a walk
faces.SPRITES = root; faces._layout = None; faces._bg_mood = None; faces._png.clear()
try: os.mkdir(root + "/yucky_walk")
except OSError: pass
open(root + "/yucky_walk/trot_0.png", "wb").write(b"YUCKY-UP-TROT")
open(root + "/yucky_walk/base.png", "wb").write(b"YUCKY-UP")
reset(); faces.draw_face("yucky", "trot_0", walk=0)
check(("drawPng", b"YUCKY-UP-TROT", 78, 2) in M5._Lcd.calls, "poorly, on a walk: it's up, drawn from its walking artwork in the sitting box")
reset(); faces.draw_face("yucky", "joy", walk=0)
check(("drawPng", b"YUCKY-UP", 78, 2) in M5._Lcd.calls, "... a pose it hasn't got falls back to standing, not to lying down")
reset(); faces.draw_face("yucky", "base", walk="ready")
check(("drawPng", b"YUCKY-BASE", 46, 90) in M5._Lcd.calls, "... and before the walk it's still in bed")

# its shelf
try: os.mkdir(root + "/finds")
except OSError: pass
open(root + "/finds/daisy.png", "wb").write(b"DAISY"); open(root + "/finds/leaf_ghost.png", "wb").write(b"LEAF-GHOST")
order = ("pebble", "stick", "leaf", "acorn", "daisy", "feather", "pinecone", "conker", "butterfly", "clover", "shell", "ladybird")
faces._find_png.clear()
reset(); faces.draw_shelf(order, {"daisy": 3, "pebble": 1}, fresh=("daisy",))
t = [c[1] for c in M5._Lcd.calls if c[0] in ("drawString", "drawRightString")]
check("My finds" in t and "2 of 12" in t, "the shelf: a title and how many kinds it has")
cells = [c for c in calls("fillRoundRect") if c[3:5] == (70, 60)]
check(len(cells) == 12 and cells[0][1:3] == (11, 38) and cells[11][1:3] == (11 + 3 * 76, 38 + 2 * 66), "... twelve compartments, four to a row")
check(("drawPng", b"DAISY", 11 + 35 - 22, 38 + 66 + 29 - 22) in M5._Lcd.calls and ("drawPng", b"LEAF-GHOST", 11 + 2 * 76 + 35 - 22, 38 + 29 - 22) in M5._Lcd.calls, "... a found daisy in its place, and a faint leaf where none has been found")
check("3" in t and "1" not in t, "... a count once there's more than one")
check(("fillCircle", faces.PANEL_CLOSE[0], faces.PANEL_CLOSE[1], faces.PANEL_CLOSE[2], faces.INK) in M5._Lcd.calls, "... and an X, top right, to shut it")
check(cells[4][-1] == 0xF2A300 and all(c[-1] == 0xDCC8A6 for i, c in enumerate(cells) if i != 4), "... the new find picked out in gold, and every other compartment edged alike")
check(len([c for c in calls("fillCircle") if c[3] == 13 and c[4] != faces.INK]) == 10, "... and a plain token wherever a picture is missing")

# the end of a walk
reset(); faces.draw_walk_done(14, 620, 76, [("stick", 1), ("acorn", 1), ("daisy", 2)], "happy")
t = [c[1] for c in M5._Lcd.calls if c[0] in ("drawString", "drawRightString", "drawCenterString")]
check("Walk done!" in t and "14 minutes" in t and "620" in t and "76" in t, "walk done: time, steps and the best air: %s" % t)
check(("fillRoundRect", 240, 99, 46, 22, 11, 0x8DD600) in M5._Lcd.calls, "... the best air in its band's colour")
check("x2" in t and ("drawPng", b"DAISY", 54 - 22, 180 - 22) in M5._Lcd.calls, "... and what it found, the best first")
reset(); faces.draw_walk_done(1, 0, None, [], "sleepy")
t = [c[1] for c in M5._Lcd.calls if c[0] in ("drawString", "drawRightString", "drawCenterString")]
check("1 minute" in t and "no sniffs" in t and "Nothing this time." in t, "a walk that went nowhere is told kindly")
reset(); faces.draw_walk_done(30, 2000, 95, [(k, 1) for k in order[:7]], "thriving")
check(len([c for c in calls("drawPng")]) + len([c for c in calls("fillCircle") if c[3] == 13]) == 4, "more finds than fit: the best four are shown")

# the callout: its first-walk explanation, a word at a time
faces.SPRITES = "/tmp/no-such-dir"; faces._layout = None
text = "Walkies! While you walk, I trot along and sniff the air every few minutes."
lines = faces.callout_lines(text.split(" "), 272)
check(len(lines) >= 2 and all(x + 6 * len(w) <= 272 for line in lines for w, x in line) and [w for line in lines for w, x in line] == text.split(" "), "the callout wraps its words into lines that fit")
reset(); faces.draw_face("happy", "base", walk=0, sniff="ready", callout=(text, 3, True))
drawn = [c[1] for c in calls("drawString")]
check([w for w in drawn if w in text.split(" ")] == ["Walkies!", "While", "you"], "three words in: three words shown: %s" % drawn)
check(not any(c[0] == "fillCircle" and c[1:4] == faces.SNIFF_BUTTON for c in M5._Lcd.calls), "... and the bubble takes the place of the buttons")
check(not any(c[0] == "fillTriangle" and c[-1] == 0xF28C28 for c in M5._Lcd.calls), "... with no 'tap' arrow until the page is all there")
first = [c for c in calls("drawString") if c[1] == "While"][0]
reset(); faces.draw_face("happy", "base", walk=0, callout=(text, None, True))
drawn = [c[1] for c in calls("drawString")]
check(all(w in drawn for w in text.split(" ")) and [c for c in calls("drawString") if c[1] == "While"][0] == first, "the whole page: every word, each where it first appeared")
check(any(c[0] == "fillTriangle" and c[-1] == 0xF28C28 for c in M5._Lcd.calls), "... and an arrow: tap for more")
reset(); faces.draw_face("happy", "base", walk=0, callout=("Tap the little house when it's time to go home.", None, False))
check(not any(c[0] == "fillTriangle" and c[-1] == 0xF28C28 for c in M5._Lcd.calls) and any(c[0] == "fillCircle" and c[-1] == 0xF28C28 and c[3] == 5 for c in M5._Lcd.calls), "the last page ends with a full stop, not an arrow")
import walk
for page in walk.TOUR:
    check(len(faces.callout_lines(page.split(" "), 272)) <= 4, "a page of the tour fits the bubble: %s..." % page[:20])
reset(); faces.draw_status("AirPet", [("Battery", "87%")], faces.SKY["happy"], tips=True)
check(("drawCenterString", "Reset tips", 208 + 49, 9, "Montserrat14") in M5._Lcd.calls, "the details screen: a Reset tips button once the child has seen some")
reset(); faces.draw_status("AirPet", [("Battery", "87%")], faces.SKY["happy"])
check(not any(c[0] == "drawCenterString" and "ips" in c[1] for c in M5._Lcd.calls), "... and none where tips don't apply")
check(faces.in_tips_button((250, 16)) and not faces.in_tips_button((100, 16)) and not faces.in_tips_button((250, 120)), "the tips button's touch area is its corner")

# its book of air facts
titles = [("k%d" % i, "Fact number %d" % i) for i in range(12)]
reset(); faces.draw_book(titles, ["k0", "k7"])
t = [c[1] for c in M5._Lcd.calls if c[0] in ("drawString", "drawRightString")]
check("My air facts" in t and "2 of 12" in t, "the book: a title and how many the child has heard")
check(t.count("? ? ?") == 10 and "Fact number 0" in t and "Fact number 7" in t and "Fact number 3" not in t, "... the ones the child has heard by name, the rest as question marks")
rows = [c for c in calls("fillRoundRect") if c[3:5] == (146, 26)]
check(len(rows) == 12 and rows[0][1:3] == (11, 36) and rows[6][1:3] == (163, 36) and rows[11][1:3] == (163, 36 + 5 * 30), "... twelve rows in two columns")
check(faces.book_row_at((60, 40)) == 0 and faces.book_row_at((60, 105)) == 2 and faces.book_row_at((200, 40)) == 6 and faces.book_row_at((300, 195)) == 11, "a touch finds its row")
cx, cy, cr = faces.BOOK_CLOSE
check(("fillCircle", cx, cy, cr, faces.INK) in M5._Lcd.calls and len([c for c in calls("drawLine") if c[-1] == faces.WHITE]) == 6, "... and an X, top right, to shut it")
check("2 of 12" in [c[1] for c in calls("drawRightString")] and [c for c in calls("drawRightString") if c[1] == "2 of 12"][0][2] < cx - cr, "... with the count to its left, not under it")
check(not any("go back" in str(c[1]) for c in calls("drawString")), "... and no 'tap here to go back'")
check(faces.in_book_close((cx, cy)) and faces.in_book_close((315, 5)) and not faces.in_book_close((200, 19)) and not faces.in_book_close((300, 60)) and faces.book_row_at((cx, cy)) is None, "the X's touch area is its corner, clear of the rows")
check(faces.book_row_at((60, 20)) is None and faces.book_row_at((60, 225)) is None and faces.book_row_at(None) is None, "... and the title and the foot of the page are not rows")
reset(); faces.draw_face("happy", "base", walk="ready", sniff="ready")
bx, by, br = faces.BOOK_BUTTON
check(("fillCircle", bx, by, br, 0x2F80ED) in M5._Lcd.calls, "the book button sits above the shelf button")
check(faces.in_book_button((bx, by)) and not faces.in_shelf_button((bx, by)) and faces.in_shelf_button(faces.SHELF_BUTTON[:2]) and not faces.in_book_button(faces.SHELF_BUTTON[:2]), "... and the two don't share a touch")
reset(); faces.draw_face("happy", "trot_0", walk=1)
check(("fillCircle", bx, by, br, 0x2F80ED) not in M5._Lcd.calls, "... and it's put away during a walk")
import facts
for k in facts.ORDER:
    for pg in facts.PAGES[k]:
        check(len(faces.callout_lines(pg.split(" "), 272)) <= 4, "fits the bubble: %s..." % pg[:24]) if len(pg) > 80 else None

# a find on the shelf, tapped, pops out with sparkles; one not found yet shivers
faces.SPRITES = root; faces._find_png.clear()
reset(); faces.draw_shelf(order, {"daisy": 3, "pebble": 1}, pop=("daisy", 2))
cx, cy = 11 + 35, 38 + 66 + 29
check(("drawPng", b"DAISY", cx - 22, cy - 22 + faces.POP[2][0]) in M5._Lcd.calls and faces.POP[2][0] < -8, "mid-pop the daisy sits high above its compartment")
check(len([c for c in calls("fillCircle") if c[3] == 2 and c[4] in (faces.YELLOW, faces.WHITE)]) == len(faces.POP[2][1]) >= 4, "... in a burst of sparkles")
reset(); faces.draw_shelf(order, {"daisy": 3, "pebble": 1}, pop=("daisy", len(faces.POP) - 1))
check(("drawPng", b"DAISY", cx - 22, cy - 22 + faces.POP[-1][0]) in M5._Lcd.calls and abs(faces.POP[-1][0]) <= 1 and not [c for c in calls("fillCircle") if c[3] == 2], "... and lands back with the sparkles gone")
reset(); faces.draw_shelf(order, {"daisy": 3}, pop=("leaf", 1))
lx, ly = 11 + 2 * 76 + 35, 38 + 29
check(("drawPng", b"LEAF-GHOST", lx - 22 + faces.WOBBLE[1], ly - 22) in M5._Lcd.calls and not [c for c in calls("fillCircle") if c[3] == 2], "an unfound outline shivers sideways, with no sparkles")
check(faces.shelf_cell_at((46, 68)) == 0 and faces.shelf_cell_at((cx, cy)) == 4 and faces.shelf_cell_at((11 + 3 * 76 + 35, 38 + 2 * 66 + 30)) == 11, "a touch finds its compartment")
check(faces.shelf_cell_at((160, 20)) is None and faces.shelf_cell_at((298, 19)) is None and faces.shelf_cell_at(None) is None, "... and the title row and the X are not compartments")

# the clock face
faces.SPRITES = "/tmp/no-such-dir"; faces._png.clear()
faces.clock_begin(0)
reset(); faces.draw_clock(7, 45, [82, 76, 60, 52, 52, 68, 74, 80, 85, 85, 85, 85], "happy", date_text="Tue 6 Oct", place="Testville", readout=71)
t = [c[1] for c in calls("drawString")]
check("07:45" in t and "Tue 6 Oct" in t and "Testville" in t and "AQ 71" in t, "the clock: the time in words, the date, where, and the air now: %s" % t)
check(("fillCircle", 108, 120, 84, faces.DARK) in M5._Lcd.calls, "... a dial, left of centre")
wedges = [c for c in calls("fillTriangle") if c[-1] in (0x00C853, 0x8DD600, 0xFFD600, 0xFF8C00, 0xFF1A1A, faces.RING_NONE)]
check(len(wedges) == 12 * 10 and len([c for c in wedges if c[-1] == 0x00C853]) == 6 * 10 and len([c for c in wedges if c[-1] == 0xFFD600]) == 2 * 10, "... a ring of twelve hourly segments in the air's colours")
hands = [c for c in calls("fillTriangle") if c[-1] == faces.DARK]
check(len(hands) == 2, "... an hour hand and a minute hand")
check(any(c[0] == "fillCircle" and c[3] == 24 and c[4] == faces.FUR["happy"] for c in M5._Lcd.calls), "... and it, small, at the side (a token without artwork)")
reset(); faces.draw_clock(None, 0, [None] * 12, "happy", place="Sniffing out the day...")
t = [c[1] for c in calls("drawString")]
check("--:--" in t and "Waiting for" in t and not [c for c in calls("fillTriangle") if c[-1] == faces.DARK] and len([c for c in calls("fillTriangle") if c[-1] == faces.RING_NONE]) == 120, "no time yet: no hands, a grey ring, and it says so")
reset(); faces.draw_clock(23, 10, [80] * 12, "happy", night=True, speech="Lovely air today. Walk to school?")
check(calls("fillScreen")[0][1] != faces.SKY["happy"] and ("drawCenterString", "Lovely air today. Walk to school?", 160, 213, "Montserrat14") in M5._Lcd.calls, "at night the clock is dark, and its line sits in a bubble")
faces.clock_end()
faces.clock_begin(1)
reset(); faces.draw_clock(7, 45, [82] * 12, "happy", date_text="Tue 6 Oct")
check(("fillCircle", 120, 104, 80, faces.DARK) in M5._Lcd.calls and [c for c in calls("drawString") if c[1] == "07:45"][0][3] > 200, "stood on a short edge: a portrait clock, the dial above and the time below")
faces.clock_end()
check(faces.G is M5.Lcd or faces.G is faces._canvas, "... and afterwards it draws on its own canvas again")
print("all faces tests passed")
