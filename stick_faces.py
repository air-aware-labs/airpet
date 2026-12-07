# stick_faces.py — everything that draws AirPet on the M5Stack StickS3: 135 x 240,
# portrait, no touch. The screens match the design page's StickS3 section
# (design/moods.html, stFace and friends): a strip in the air's colour at the top with it
# mood and the score, its picture under it, and a hint just above the front button saying
# what a press and a hold do. A small notch on the right edge marks the side button.
#
# Its pictures are sprites_stick/<mood>/<pose>.png (135 x 184, the scene baked in), drawn
# by `just stick-sprites`. Like faces.py, every frame is composed on an off-screen canvas
# and pushed whole, so nothing flickers.

import json
import os

import M5

import walk

W, H = 135, 240
DOG_Y, DOG_H = 30, 184                  # its picture: under the strip, down to the hint
HINT_Y = 214
SPRITES = "/flash/sprites_stick"

INK, MUTED, WHITE = 0x1A2238, 0x62574F, 0xFFFFFF
ORANGE, DARK, LEAD, YELLOW, PINK = 0xF28C28, 0x3B2A22, 0xE8546A, 0xFFD34D, 0xF0627C
SHELF_BACK, CELL, CELL_EDGE, CELL_POP, DOT = 0xEAD9BC, 0xFFF8EA, 0xDCC8A6, 0xFFF1B8, 0x8A6A4A
BOOK_BACK, CARD, FACT_BACK, ACCENT = 0xF3E3C3, 0xFFFBF2, 0xFFF6E2, 0xB85E14
TODAY_BACK, BAR_NONE, DETAILS_BACK, UNKNOWN = 0xFBF8F2, 0xE2DED6, 0xF4F8FD, 0xC9D3DA
HOUSE, BAG, STRAP, DIVIDER = 0xE8A87C, 0xB9844F, 0x7A5230, 0xE6DDD0
SKY = {"thriving": 0xA9E2FA, "happy": 0xBFE8F8, "sleepy": 0xD9E4E8, "panting": 0xDCCBA6, "yucky": 0xBDB9A2}
GROUND = {"thriving": 0x7CCB6A, "happy": 0x8FD07A, "sleepy": 0xA6C596, "panting": 0xB4AE84, "yucky": 0x9E9C84}
FUR = {"thriving": 0xE8973F, "happy": 0xE8973F, "sleepy": 0xE09444, "panting": 0xD9924C, "yucky": 0xD2A26C}
# the watch's bands (80 / 60 / 40 / 20), as on the CoreS3's AQ capsule: (fill, ink)
BANDS = ((80, 0x00C853, INK), (60, 0x8DD600, INK), (40, 0xFFD600, INK), (20, 0xFF8C00, INK), (0, 0xFF1A1A, WHITE))

def band(score):
    if score is None:
        return UNKNOWN, INK
    for floor, fill, ink in BANDS:
        if score >= floor:
            return fill, ink
    return BANDS[-1][1], BANDS[-1][2]

G = M5.Lcd
_canvas = None
_png = {}                               # "mood/pose" -> PNG bytes (False = not on the device)
_have_art = None

def begin():
    global G, _canvas, _have_art
    if _canvas is not None:
        try:
            _canvas.delete()
        except Exception:
            pass
    _png.clear()
    _canvas, G, _have_art = None, M5.Lcd, None
    try:
        _canvas = M5.Lcd.newCanvas(W, H, 16, True)
        G = _canvas
    except Exception as e:
        print("stick_faces: no canvas, drawing direct:", e)

def flush():
    if _canvas is not None:
        _canvas.push(0, 0)

def _art():
    global _have_art
    if _have_art is None:
        try:
            _have_art = "happy.pack" in os.listdir(SPRITES) or "happy" in os.listdir(SPRITES)
        except OSError:
            _have_art = False
    return _have_art and _canvas is not None

_packs = {}                             # folder -> (pack path, data start, {name: [offset, length]}) or False

def _pack(folder):
    """A folder's pack file (tools/pack_sprites.py), read once: where the data starts and
    the index of names; False if there is no pack."""
    found = _packs.get(folder)
    if found is None:
        path = "%s/%s.pack" % (SPRITES, folder)
        try:
            with open(path, "rb") as f:
                if f.read(4) != b"PACK":
                    raise OSError("not a pack")
                n = int.from_bytes(f.read(4), "big")
                found = (path, 8 + n, json.loads(f.read(n).decode()))
        except (OSError, ValueError):
            found = False
        _packs[folder] = found
    return found

def _load(path):
    """The bytes of SPRITES/<folder>/<name>.png: a slice of the folder's pack (one file a
    folder, since flash rounds every file up to 4 KB), or the file itself when there is no
    pack. Kept once read; False if there is no such sprite."""
    data = _png.get(path)
    if data is None:
        parts = path.split("/")
        name = parts[-1][:-4] if parts[-1].endswith(".png") else parts[-1]
        pack = _pack(parts[-2]) if len(parts) >= 2 else False
        try:
            if pack:
                at = pack[2].get(name)
                if at is None:
                    raise OSError("not in the pack")
                with open(pack[0], "rb") as f:
                    f.seek(pack[1] + at[0])
                    data = f.read(at[1])
            else:
                with open(path, "rb") as f:
                    data = f.read()
        except OSError:
            data = False
        _png[path] = data
    return data

def _pose_png(mood, pose, art=None):
    folder = art or mood
    data = _load("%s/%s/%s.png" % (SPRITES, folder, pose))
    if not data and pose != "base":
        return _pose_png(mood, "base", art)     # the lying dog has fewer poses
    return data or None

# ---- text ----
_fonts = None

def _font(size):
    global _fonts
    if _fonts is None:
        try:
            _fonts = M5.Lcd.FONTS
        except Exception:
            _fonts = False
    if not _fonts:
        return None
    try:
        return getattr(_fonts, "Montserrat%d" % size)
    except Exception:
        return None

def text(x, y, s, size=14, color=INK, bg=WHITE, align="l"):
    """s at (x, y), y the top. align: l, c (x is the centre) or r (x is the right edge)."""
    try:
        G.setTextColor(color, bg)
        G.setTextSize(1)
        font = _font(size)
        if font is not None:
            G.setFont(font)
        if align != "l":
            w = G.textWidth(s)
            x -= w // 2 if align == "c" else w
        if font is not None:
            G.drawString(s, x, y, font)
        else:
            G.drawString(s, x, y)
    except Exception as e:
        print("stick_faces: text failed:", e)

def wrap(s, n):
    """Greedy, so a prefix wraps like the whole: words can appear one at a time."""
    out, line = [], ""
    for w in s.split(" "):
        nxt = (line + " " + w) if line else w
        if len(nxt) > n and line:
            out.append(line)
            line = w
        else:
            line = nxt
    if line:
        out.append(line)
    return out

# ---- the pieces every screen shares ----
def _house(x, y):
    G.fillTriangle(x - 9, y + 1, x + 9, y + 1, x, y - 8, INK)
    G.fillRect(x - 7, y, 14, 8, INK)
    G.fillTriangle(x - 6, y, x + 6, y, x, y - 5, HOUSE)
    G.fillRect(x - 5, y, 10, 6, HOUSE)
    G.fillRect(x - 1, y + 2, 3, 4, INK)          # the door

def _paw(x, y):
    G.fillCircle(x, y + 3, 4, INK)
    for dx, dy in ((-5, -2), (-2, -5), (2, -5), (5, -2)):
        G.fillCircle(x + dx, y + dy, 2, INK)

def _strip(label, score, where=None, mood=None, battery=None):
    """Its mood, its battery and the score on the band's colour, each on white. Its mood is
    its emoji on a white disc (sprites_stick/emoji/, baked on the band's colour), not the
    word: "Thriving" crowded the pills (16 Oct 2026); the word is the fallback. where =
    "home" or "out" puts a house or a paw print in the score's pill: a pill of its own under
    the strip covered its ears. battery, a (level, powered) pair, gets the middle pill
    (1 Nov 2026: it was a pill under the strip, and the three on one bar look tidier)."""
    fill, ink = band(score)
    G.fillRect(0, 0, W, 30, fill)
    emoji = _load("%s/emoji/%s.png" % (SPRITES, mood)) if mood and _art() else None
    if emoji:
        G.drawPng(emoji, 3, 3)
    else:                                          # no emoji on the device: its initial on the disc
        G.fillCircle(15, 15, 11, WHITE)
        text(15, 7, label[:1], 16, INK, WHITE, "c")
    if battery is not None:
        _battery(*battery)
    G.fillRoundRect(BATTERY_PILL_X + 34, 4, 66, 22, 11, WHITE)
    if where == "out":
        _paw(78, 15)
    elif where:
        _house(78, 15)
    text(112, 7, "?" if score is None else str(score), 16, INK, WHITE, "c")

def _bag(n, ready):
    """Its bag, top left: the sniffs it's carrying, outlined in orange with a star once
    they're ready to unpack."""
    G.fillRoundRect(6, 36, 46, 22, 11, ORANGE if ready else WHITE)
    G.fillRoundRect(8, 38, 42, 18, 9, WHITE)
    G.drawCircle(20, 43, 5, STRAP)               # the strap, mostly hidden behind the bag
    G.fillRoundRect(11, 42, 18, 13, 4, INK)
    G.fillRoundRect(12, 43, 16, 11, 3, BAG)
    G.fillRect(12, 46, 16, 1, INK)               # the flap
    G.fillCircle(20, 48, 2, YELLOW)
    text(40, 41, str(n), 14, INK, WHITE, "c")
    if ready:
        _star(51, 37, 5, YELLOW)

BATTERY_PILL_X = 31                     # the strip's middle pill: emoji disc, battery, then the score

def _battery(level, powered):
    """Its battery, in its own white pill on the strip: green, amber under half, red under a
    fifth, and a bolt across it on USB power. level is 0-100 or None."""
    G.fillRoundRect(BATTERY_PILL_X, 4, 30, 22, 11, WHITE)
    bx, by, bw, bh = BATTERY_PILL_X + 5, 10, 18, 10
    G.fillRoundRect(bx, by, bw, bh, 3, INK)                    # body
    G.fillRect(bx + bw, by + 3, 2, bh - 6, INK)                # nub
    G.fillRoundRect(bx + 2, by + 2, bw - 4, bh - 4, 2, WHITE)  # the empty inside
    if level is not None:
        colour = 0x00A650 if level > 50 else 0xE8A200 if level > 20 else 0xE0362C
        fw = max(2, (bw - 4) * max(0, min(100, level)) // 100)
        G.fillRect(bx + 2, by + 2, fw, bh - 4, colour)             # fills the inside, as on the design page
    if powered:                                                # a bolt across the middle
        cx, cy = bx + bw // 2, by + bh // 2
        G.fillTriangle(cx + 2, cy - 5, cx - 3, cy + 1, cx + 1, cy + 1, INK)
        G.fillTriangle(cx - 2, cy + 5, cx + 3, cy - 1, cx - 1, cy - 1, INK)

def _hint(s):
    G.fillRoundRect(6, HINT_Y, 123, 22, 11, WHITE)
    G.fillCircle(16, HINT_Y + 11, 5, ORANGE)
    text(25, HINT_Y + 5, s, 12, INK, WHITE)

def _side_tab():
    G.fillTriangle(W, 112, W - 6, 120, W, 128, WHITE)   # beside the side button, halfway down

def _dots(n, cur, on, y):
    for j in range(n):
        x = int(67.5 + (j - (n - 1) / 2) * 9.5)
        if j == cur:
            G.fillCircle(x, y, 4, INK)
        elif on(j):
            G.fillCircle(x, y, 3, DOT)
        else:
            G.drawCircle(x, y, 3, DOT)

def _star(x, y, r, c):
    G.fillTriangle(x, y - r, x - r // 3, y, x + r // 3, y, c)
    G.fillTriangle(x, y + r, x - r // 3, y, x + r // 3, y, c)
    G.fillTriangle(x - r, y, x, y - r // 3, x, y + r // 3, c)
    G.fillTriangle(x + r, y, x, y - r // 3, x, y + r // 3, c)

def _heart(x, y, r, c):
    G.fillCircle(x - r // 2, y - r // 3, r // 2 + 1, c)
    G.fillCircle(x + r // 2, y - r // 3, r // 2 + 1, c)
    G.fillTriangle(x - r - 1, y - r // 6, x + r + 1, y - r // 6, x, y + r, c)

def _hearts(t):
    # t counts frames; each heart rises and fades in turn (faded = drawn smaller)
    for j, (x, y, r) in enumerate(((22, 128, 8), (113, 112, 7), (28, 92, 7))):
        u = ((t / 12) + j * 0.33) % 1
        if 0.08 < u < 0.92:
            _heart(x, int(y - 30 * u), r if 0.2 < u < 0.7 else r - 3, PINK)

def say(words):
    """Its words in a white bubble at the bottom, at most three lines."""
    lines = wrap(words, 13)[:3]
    h = len(lines) * 18 + 12
    y = 234 - h
    G.fillTriangle(60, y + 1, 75, y + 1, 67, y - 8, WHITE)
    G.fillRoundRect(6, y, 123, h, 12, WHITE)
    for j, line in enumerate(lines):
        text(67, y + 7 + j * 18, line, 16, INK, WHITE, "c")

# the lead, as beads: the CoreS3's curve (faces._lead) moved into this crop of it
_SCALE = 0.78488
_COLLAR_DROP = {"sleepy": 7, "panting": 10}
_POSE_LIFT = {"trot_0": (7, 3), "trot_2": (7, 3), "trot_1": (2, 1), "hop_up": (14, 5), "hop_dn": (9, 2)}

def _at(x, y):
    return int((x - 74) * _SCALE), int(DOG_Y + (y - 2) * _SCALE)

def _lead(mood, pose):
    well = mood in ("thriving", "happy")
    lift = _POSE_LIFT[pose][0 if well else 1] if pose in _POSE_LIFT else (9 if mood == "thriving" else 0)
    y0 = 152 + _COLLAR_DROP.get(mood, 0) - lift
    pts = []
    for i in range(19):
        t = i / 18
        pts.append(_at((1 - t) * (1 - t) * 199 + 2 * (1 - t) * t * 262 + t * t * 324,
                       (1 - t) * (1 - t) * y0 + 2 * (1 - t) * t * (y0 + 52) + t * t * (y0 - 12)))
    for x, y in pts:
        G.fillCircle(x, y, 3, DARK)
    for x, y in pts:
        G.fillCircle(x, y, 1, LEAD)
    x, y = pts[0]
    G.fillCircle(x, y, 4, DARK)
    G.fillCircle(x, y, 2, YELLOW)

def _badge(key, stage):
    # stage 0, 1: the bubble popping open; 2: the find itself, with sparkles
    r = (12, 24, 32)[min(stage, 2)]
    G.fillCircle(67, 100, r + 3, DARK)
    G.fillCircle(67, 100, r, WHITE)
    if stage >= 2:
        data = _load("%s/finds/%s_56.png" % (SPRITES, key)) if _art() else None
        if data:
            G.drawPng(data, 67 - 28, 100 - 28)
        else:
            G.fillCircle(67, 100, 14, ORANGE)
        _star(26, 66, 6, YELLOW)
        _star(110, 72, 5, YELLOW)

def _plain_dog(mood):
    # no artwork on the device: a simple face, so the screen still reads
    G.fillRect(0, DOG_Y, W, DOG_H, SKY[mood])
    G.fillRect(0, 186, W, 28, GROUND[mood])
    G.fillCircle(67, 110, 44, FUR[mood])
    G.fillCircle(52, 102, 5, DARK)
    G.fillCircle(82, 102, 5, DARK)
    G.fillCircle(67, 122, 6, DARK)

# ---- screens ----
def face(mood, pose="base", label="", score=None, hint=None, speech=None, bag=None,
         lead=False, hearts=None, badge=None, art=None, where=None, battery=None):
    """Its face: the strip, its picture, and whatever it's up to on top of it. battery is
    a (level, powered) pair, or None before the first reading."""
    G.fillRect(0, DOG_Y + DOG_H - 8, W, H - DOG_Y - DOG_H + 8, GROUND[mood])
    data = _pose_png(mood, pose, art) if _art() else None
    if data:
        G.drawPng(data, 0, DOG_Y)
    else:
        _plain_dog(mood)
    if lead:
        _lead(mood, pose)
    if hearts is not None:
        _hearts(hearts)
    _strip(label, score, where, mood, battery)
    if bag is not None:                                # (sniffs in its bag, ready to unpack?)
        _bag(*bag)
    if badge is not None:
        _badge(*badge)
    if speech:
        say(speech)
    elif hint:
        _hint(hint)
    _side_tab()
    flush()

TIER_WORDS = ("Any air will do", "Needs good air", "Cleanest air only")

def shelf(counts, idx, pop=None, hint=""):
    """One find at a time, with dots for all twelve. pop = frame of a find popping out
    (or, for one not found yet, shivering)."""
    key = walk.ORDER[idx]
    n = counts.get(key, 0)
    G.fillScreen(SHELF_BACK)
    text(8, 7, "My finds", 16, INK, SHELF_BACK)
    text(128, 10, "%d of %d" % (len([k for k in walk.ORDER if counts.get(k)]), len(walk.ORDER)), 12, MUTED, SHELF_BACK, "r")
    popping = pop is not None and n
    G.fillRoundRect(10, 32, 115, 118, 12, CELL_POP if popping else CELL)
    G.drawRoundRect(10, 32, 115, 118, 12, CELL_EDGE)
    dx = (3, -3, 3, -3, 2, -2)[pop] if pop is not None and not n and pop < 6 else 0
    dy = -(6, 10, 6, 3, 0)[pop] if popping and pop < 5 else 0
    data = _load("%s/finds/%s%s.png" % (SPRITES, key, "" if n else "_ghost")) if _art() else None
    if data:
        G.drawPng(data, 19 + dx, 43 + dy)
    else:
        G.fillCircle(67 + dx, 91 + dy, 30, ORANGE if n else CELL_EDGE)
    if popping and pop < 9:
        for j, (x, y) in enumerate(((24, 52), (112, 60), (30, 140), (106, 132), (67, 42))):
            _star(x, y - pop * 2, 4 + ((pop + j) % 3) * 2, YELLOW if j % 2 else WHITE)
    name = walk.NAMES[key]
    text(67, 158, name[0].upper() + name[1:] if n else "? ? ?", 16, INK, SHELF_BACK, "c")
    text(67, 180, ("%d found" % n if n > 1 else "Found once") if n else TIER_WORDS[walk.TIERS[key]], 12, MUTED, SHELF_BACK, "c")
    _dots(len(walk.ORDER), idx, lambda j: counts.get(walk.ORDER[j]), 204)
    if hint:
        _hint(hint)
    _side_tab()
    flush()

def book(order, titles, heard, idx, hint=""):
    """Its air facts, one a page: the ones it has told by title, the rest hidden."""
    key = order[idx]
    told = key in heard
    G.fillScreen(BOOK_BACK)
    text(8, 7, "Air facts", 16, INK, BOOK_BACK)
    text(128, 10, "%d of %d" % (len(heard), len(order)), 12, MUTED, BOOK_BACK, "r")
    G.fillRoundRect(10, 32, 115, 140, 12, CARD)
    G.drawRoundRect(10, 32, 115, 140, 12, CELL_EDGE)
    text(20, 42, str(idx + 1), 14, ACCENT, CARD)
    lines = wrap(titles[key], 12) if told else ["? ? ?"]
    y0 = 90 - (len(lines) - 1) * 11
    for j, line in enumerate(lines):
        text(67, y0 + j * 22, line, 18, INK if told else 0xB3A58F, CARD, "c")
    text(67, 148, "Read" if told else "Not read yet", 12, MUTED, CARD, "c")
    _dots(len(order), idx, lambda j: order[j] in heard, 192)
    if hint:
        _hint(hint)
    _side_tab()
    flush()

def fact(title, shown, page, pages, hint=""):
    """A fact told a word at a time: shown is the words so far on this page. The hint
    says what the front button does: the next page, or back to its face after the last."""
    G.fillScreen(FACT_BACK)
    text(8, 8, title, 14, ACCENT, FACT_BACK)
    if pages > 1:
        text(128, 9, "%d/%d" % (page + 1, pages), 12, MUTED, FACT_BACK, "r")
    for j, line in enumerate(wrap(shown, 14)[:9]):
        text(8, 34 + j * 19, line, 16, INK, FACT_BACK)
    if hint:
        _hint(hint)
    _side_tab()
    flush()

def today(bars, now_i, score, best, hint=""):
    """Today in two-hour bars (None = no reading), the one now outlined."""
    G.fillScreen(TODAY_BACK)
    text(8, 7, "Today", 16, INK, TODAY_BACK)
    fill, ink = band(score)
    G.fillRoundRect(93, 4, 38, 22, 11, fill)
    text(112, 7, "?" if score is None else str(score), 16, ink, fill, "c")
    G.fillRect(8, 172, 119, 1, 0xD8D2C6)
    for j, v in enumerate(bars):
        x = 9 + j * 10
        if v is None:
            G.fillRoundRect(x, 168, 8, 4, 2, BAR_NONE)
            continue
        h = max(4, int(v * 1.2))
        G.fillRoundRect(x, 172 - h, 8, h, 3, band(v)[0])
        if j == now_i:
            G.drawRoundRect(x - 1, 171 - h, 10, h + 2, 3, INK)
    # under the start of the hour each names, with a tick: "noon" (32 px) and its neighbours
    # touched at 30 px apart on the device, so noon is "12" (11 px)
    for j, word in ((3, "6am"), (6, "12"), (9, "6pm")):
        x = 8 + j * 10
        G.fillRect(x, 173, 1, 4, MUTED)
        text(x, 179, word, 12, MUTED, TODAY_BACK, "c")
    if best:
        text(8, 196, best, 12, INK, TODAY_BACK)
    if hint:
        _hint(hint)
    _side_tab()
    flush()

def details(name, rows, hint=""):
    """For grown-ups: label over value, six rows at most."""
    G.fillScreen(DETAILS_BACK)
    text(8, 7, name, 16, INK, DETAILS_BACK)
    for j, (label, value) in enumerate(rows[:6]):
        text(8, 32 + j * 29, label, 12, MUTED, DETAILS_BACK)
        text(8, 45 + j * 29, value[:19], 14, INK, DETAILS_BACK)
    if hint:
        _hint(hint)
    _side_tab()
    flush()

MENU_ROW = 19                           # a row's height; nine rows fit between the title and the hint
MENU_ROWS = 9                           # past this the menu scrolls with the chosen row (7 Nov 2026: ten items)

def menu(labels, at, mood, hint=""):
    """The menu (6 Nov 2026): a list, the chosen row filled in orange. The side
    button steps down it and the front button picks, so the hint says both."""
    G.fillScreen(SKY[mood])
    G.fillRoundRect(6, 8, 123, 200, 12, WHITE)
    text(18, 15, "Menu", 16, INK, WHITE)
    top = max(0, min(at - MENU_ROWS + 1, len(labels) - MENU_ROWS))   # keep the chosen row in view
    for j, label in enumerate(labels[top:top + MENU_ROWS]):
        y = 34 + j * MENU_ROW
        if top + j == at:
            G.fillRoundRect(10, y - 1, 115, 18, 9, ORANGE)   # round the 16 px text box at y + 1: 17 px left a line of it below
            text(20, y + 1, label, 14, WHITE, ORANGE)
        else:
            text(20, y + 1, label, 14, INK, WHITE)
    if top > 0:                                                    # more above, more below
        G.fillTriangle(110, 24, 118, 24, 114, 19, MUTED)
    if top + MENU_ROWS < len(labels):
        G.fillTriangle(110, 203, 118, 203, 114, 207, MUTED)
    if hint:
        _hint(hint)
    _side_tab()
    flush()

def _clock(hour, minute):
    return "%d:%02d%s" % (hour % 12 or 12, minute, "am" if hour < 12 else "pm")

STRIP_MAX = 24                          # blocks in the unpacking strip: past this a block is a group of sniffs

def strip(scores):
    """The unpacking strip's blocks: a sniff each, or past STRIP_MAX sniffs (a bag holds
    200) groups in order, each the average of its known scores (None: none known)."""
    n = len(scores)
    if n <= STRIP_MAX:
        return list(scores)
    out = []
    for j in range(STRIP_MAX):
        known = [v for v in scores[j * n // STRIP_MAX:(j + 1) * n // STRIP_MAX] if v is not None]
        out.append(sum(known) // len(known) if known else None)
    return out

def _moment(y, word, moment):
    """A line of the trip page: "Best 10am" and the score in its band's pill. The hour alone:
    the one it's filed under in today's chart, and "Worst 12:59pm" is wider than the room."""
    score, at = moment
    text(18, y, word + (" %d%s" % (at[0] % 12 or 12, "am" if at[0] < 12 else "pm") if at else ""), 12, INK, WHITE)
    fill, ink = band(score)
    G.fillRoundRect(92, y - 3, 26, 18, 9, fill)
    text(105, y - 1, str(score), 12, ink, fill, "c")

def outing(first, last, scores, best, worst, finds, mood):
    """Our trip (14 Nov 2026: out and about there's no Wi-Fi, so this page is where the
    day's air is revealed): how many sniffs, a block a sniff in its air's colour with the
    start and end times under it, the best and worst moments, and the finds. first, last =
    (hour, minute) in UK time, or None if its clock wasn't set; best, worst = (score, at)."""
    G.fillScreen(SKY[mood])
    G.fillRoundRect(6, 8, 123, 198, 12, WHITE)
    text(18, 16, "Our trip", 16, INK, WHITE)
    n = len(scores)
    text(18, 38, "%d sniff%s" % (n, "" if n == 1 else "s"), 12, MUTED, WHITE)
    blocks = strip(scores)
    w = min(14, 99 // max(1, len(blocks)))
    for j, v in enumerate(blocks):
        G.fillRoundRect(18 + j * w, 58, w - 3, 14, 4, band(v)[0])     # as the design page draws them
    if first:
        text(18, 76, _clock(*first), 12, MUTED, WHITE)
    if last and last != first:
        text(117, 76, _clock(*last), 12, MUTED, WHITE, "r")
    if best is not None:
        _moment(96, "Best", best)
    if worst is not None and worst[0] != best[0]:
        _moment(117, "Worst", worst)
    G.fillRect(18, 138, 99, 2, DIVIDER)
    text(18, 143, "I found" if finds else "Nothing new this time", 12, MUTED, WHITE)
    for j, key in enumerate(finds[:3]):
        x = 33 + j * 35
        data = _load("%s/finds/%s_44.png" % (SPRITES, key)) if _art() else None
        if data:
            G.drawPng(data, x - 22, 160)
        else:
            G.fillCircle(x, 182, 12, ORANGE)
    _hint("Press: today's air")
    _side_tab()
    flush()

QR_SIZE = 119                           # 135 wide less an 8 px quiet zone each side (was 114 at 10)

def setup_screen(phase, link_text="", why="", can_cancel=False, by_app=False):
    """Setup: a QR for the AirTrack app to scan, then how the joining is going. Under the
    QR, only "scan me": the web route (its Wi-Fi, its page, a pairing code) still works
    but is no longer on the screen (1 Nov 2026: the small grey lines were hard to read)."""
    G.fillScreen(WHITE)
    if phase in ("form", "kick"):
        text(8, 6, "Set me up", 18, INK, WHITE)
        try:
            G.drawQR(link_text, 8, 29, QR_SIZE)   # as wide as an 8 px quiet zone allows: bigger modules scan better
        except Exception as e:
            print("stick_faces: no QR:", e)
        for j, line in enumerate(("Scan me with", "your phone's", "camera.")):
            text(8, 156 + j * 19, line, 16, INK, WHITE)
        if can_cancel:                    # the usual hint: the dot is the front button
            _hint("Hold: back")
    else:
        title = {"joining": "Joining the Wi-Fi...", "wifi_ok": "Wi-Fi joined!", "redeeming": "Pairing...",
                 "done": "Paired! Hello!", "failed": "That didn't work"}.get(phase, "Setting up...")
        for j, line in enumerate(wrap(title, 11)):
            text(8, 60 + j * 26, line, 18, INK, WHITE)
        lines = wrap(why, 17) if phase == "failed" else (["Your phone will", "let go of me now."] if phase == "done" and by_app else [])
        for j, line in enumerate(lines[:6]):         # a reason that names the network runs to six
            text(8, 118 + j * 18, line, 14, MUTED, WHITE)
    flush()

def message(title, lines, hint=""):
    """A plain screen of words: before it's set up, or when something needs a grown-up."""
    G.fillScreen(WHITE)
    text(8, 10, title, 18, INK, WHITE)
    for j, line in enumerate(lines[:8]):
        text(8, 44 + j * 19, line, 14, MUTED, WHITE)
    if hint:
        _hint(hint)
    flush()

FORGET_RED = 0xFF1A1A                   # the worst band's red: this one can't be undone

def forget(step, hint):
    """"Start fresh?": what it'll forget, and a bar that fills (step tenths) while the
    front button is held to say yes."""
    G.fillScreen(WHITE)
    text(8, 10, "Start fresh?", 18, INK, WHITE)
    for j, line in enumerate(("I'll forget", "my Wi-Fi, my", "grown-up and", "all I found,", "then wait to", "be set up.")):
        text(8, 44 + j * 19, line, 14, MUTED, WHITE)
    G.fillRoundRect(6, 170, 123, 16, 8, DIVIDER)
    if step > 0:
        G.fillRoundRect(6, 170, max(16, 123 * min(step, 10) // 10), 16, 8, FORGET_RED)
    _hint(hint)
    flush()
