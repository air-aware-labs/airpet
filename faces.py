# faces.py — everything that draws AirPet. Nothing in here reads a sensor or talks to
# the network.
#
# It is artwork, not code: design/moods.html is the design, `just sprites` renders every
# mood and pose from it to PNGs, and this file layers them — the mood's background, then
# the box it sits in for the pose asked for, then hearts, labels and notes on top. A pose
# is a name ("base", "joy_up", "wide"...); reactions animate by asking for one pose after
# another. If the sprites aren't on the device it is drawn from simple shapes instead
# (the original face), so the firmware still runs without them.
#
# Colours are 0xRRGGBB. If they look off, your build wants RGB565 — wrap each value with
# G.color565(r, g, b). The screen is 320x240.

import json
import math

import M5

# Everything draws to G. begin() points it at an off-screen canvas so a whole frame is
# composed out of sight and pushed in one go: no flicker, and reactions can simply
# redraw it in a new pose. Until begin() (or if the canvas can't be allocated) G is the
# screen itself and flush() does nothing.
G = M5.Lcd
_canvas = None
_fonts = None

def begin():
    global G, _canvas, _fonts, _bg, _bg_mood, _layout
    # Start clean. This module outlives a run: `just run` (and anything else that starts
    # the firmware again without a reset) re-enters here with the previous run's canvases
    # still referenced. The background canvas is a CHILD of the old frame canvas, so
    # pushing it after making a new frame writes into memory we no longer own — seen as
    # garbled strings and "NotImplementedError: opcode". Drop every reference first.
    for old in (_bg, _canvas):
        try:
            if old is not None:
                old.delete()
        except Exception:
            pass
    _bg = None
    _bg_mood = None
    _layout = None
    _png.clear()
    _canvas = None
    G = M5.Lcd
    try:
        _fonts = M5.Lcd.FONTS
    except Exception:
        _fonts = None
    try:
        _canvas = M5.Lcd.newCanvas(320, 240, 16, True)   # 16-bit, in PSRAM
        G = _canvas
    except Exception as e:
        print("faces: no canvas, drawing direct:", e)
        _canvas = None
        G = M5.Lcd

def flush():
    if _canvas is not None:
        _canvas.push(0, 0)

# ---- sprites ----
SPRITES = "/flash/sprites"
_layout = None          # {"sit": [x, y, w, h], "lie": [...], "lying": [moods]}; False = none on device
_bg = None              # the current mood's background, decoded once into its own canvas
_bg_mood = None
_png = {}               # pose -> PNG bytes for the current mood (small; decoded per frame, ~30 ms)

def _use_mood(mood):
    """Make `mood` the loaded mood. Returns False if there's no artwork for it."""
    global _layout, _bg, _bg_mood
    if _layout is None:
        try:
            with open(SPRITES + "/layout.json") as f:
                _layout = json.load(f)
        except (OSError, ValueError):
            _layout = False
    if not _layout or _canvas is None:
        return False
    if _bg_mood == mood:
        return True
    try:
        with open("%s/%s/bg.png" % (SPRITES, mood), "rb") as f:
            data = f.read()
        if _bg is None:
            _bg = _canvas.newCanvas(320, 240, 16, True)   # a child: its push() lands on the frame
        _bg.drawPng(data, 0, 0)
    except Exception as e:
        print("faces: no artwork for", mood, e)
        _bg_mood = None
        return False
    _png.clear()
    _bg_mood = mood
    return True

def _pose_png(mood, pose, art=None):
    # art: a folder of poses other than the mood's own (the poorly dog up and walking)
    key = pose if art is None else art + "/" + pose
    data = _png.get(key)
    if data is None:
        try:
            with open("%s/%s/%s.png" % (SPRITES, art or mood, pose), "rb") as f:
                data = f.read()
        except OSError:
            data = False                      # this mood has no such pose
        _png[key] = data
    if data is False and pose != "base":
        return _pose_png(mood, "base", art)
    return data or None

_find_png = {}          # "daisy" / "daisy_ghost" -> PNG bytes (44 x 44 on white), kept for good

def _find(key, x, y, ghost=False):
    """One of its finds, its 44 x 44 picture centred on (x, y). The pictures have a white
    ground, so they only ever sit on white."""
    name = key + ("_ghost" if ghost else "")
    data = _find_png.get(name)
    if data is None:
        try:
            with open("%s/finds/%s.png" % (SPRITES, name), "rb") as f:
                data = f.read()
        except OSError:
            data = False
        _find_png[name] = data
    if data and _canvas is not None:
        G.drawPng(data, x - 22, y - 22)
    else:                                     # no artwork: a plain token, so the screen still reads
        G.fillCircle(x, y, 13, blend(INK, WHITE, 0.12) if ghost else 0xE8973F)

def blend(c1, c2, a):
    """c1 faded towards c2: a = 1 is all c1, a = 0 is all c2. There's no alpha on the
    device, so a fade is a colour chosen to look like one."""
    r = int(((c1 >> 16) & 255) * a + ((c2 >> 16) & 255) * (1 - a))
    g = int(((c1 >> 8) & 255) * a + ((c2 >> 8) & 255) * (1 - a))
    b = int((c1 & 255) * a + (c2 & 255) * (1 - a))
    return (r << 16) | (g << 8) | b

# ---- palette (0xRRGGBB). If colours look off, your build wants RGB565 — wrap
# each value with G.color565(r, g, b). ----
SKY    = {"thriving":0xA9E2FA,"happy":0xBFE8F8,"sleepy":0xD9E4E8,"panting":0xDCCBA6,"yucky":0xBDB9A2}   # as in the artwork
FUR    = {"thriving":0xdf9a4c,"happy":0xdf9a4c,"sleepy":0xd39f60,"panting":0xcb9b72,"yucky":0xa9b86a}
CREAM     = 0xf7efe1
SICKCREAM = 0xc6cf94      # greenish muzzle for the poorly face
PINK   = 0xf0c3ad
DARK   = 0x2e2622
WHITE  = 0xffffff
TONGUE = 0xef6f8e
YELLOW = 0xffd23f
RED    = 0xe8657f
GREY   = 0xb9b6ad
SWEAT  = 0x9fdcea

# its moods and the score bands live in shared.py, so the StickS3 needs no faces.py (its
# flash filled up, 16 Oct 2026); imported here so faces.FACES and friends still work
from shared import FACES, LABELS, MOOD_BANDS, mood_for_score

# ---- little drawing helpers ----
def curve(x0, x1, ymid, sag, color, thick=3, steps=14):
    # parabolic stroke. sag > 0 bows downward (frown/open), sag < 0 upward (smile)
    for i in range(steps + 1):
        t = i / steps
        x = x0 + (x1 - x0) * t
        y = ymid + sag * (1 - (2 * t - 1) ** 2)
        G.fillCircle(int(x), int(y), thick, color)

def fluff_ring(cx, cy, rx, ry, n, r, color):
    # ring of little circles around an ellipse = a fluffy fur edge
    for i in range(n):
        a = 2 * math.pi * i / n
        G.fillCircle(int(cx + math.cos(a) * rx),
                          int(cy + math.sin(a) * ry), r, color)

def sparkle(x, y, c):
    G.drawLine(x - 7, y, x + 7, y, c)
    G.drawLine(x, y - 7, x, y + 7, c)
    G.fillCircle(x, y, 2, c)

def heart(x, y, c, r=5):
    G.fillCircle(x - r, y, r, c)
    G.fillCircle(x + r, y, r, c)
    G.fillTriangle(x - 2 * r + 1, y + r // 2, x + 2 * r - 1, y + r // 2, x, y + 2 * r + 3, c)

def cloud(x, y, c):
    G.fillCircle(x, y, 10, c)
    G.fillCircle(x + 12, y + 2, 12, c)
    G.fillCircle(x + 24, y, 9, c)


# ---- face parts ----
def ears(mood, fur, up=None):
    if up is None:
        up = mood in ("thriving", "happy")
    if up:                                            # perky upright
        G.fillTriangle(116, 118, 120, 62, 142, 116, fur)
        G.fillTriangle(124, 112, 124, 80, 134, 112, CREAM)
        G.fillTriangle(204, 118, 200, 62, 178, 116, fur)
        G.fillTriangle(196, 112, 196, 80, 186, 112, CREAM)
    else:                                             # folded back / droopy
        G.fillTriangle(112, 120, 96, 150, 130, 134, fur)
        G.fillTriangle(118, 128, 108, 146, 128, 136, CREAM)
        G.fillTriangle(208, 120, 224, 150, 190, 134, fur)
        G.fillTriangle(202, 128, 212, 146, 192, 136, CREAM)

def _pupils(dx, dy, r=9):
    G.fillCircle(135 + dx, 150 + dy, r, DARK)
    G.fillCircle(185 + dx, 150 + dy, r, DARK)
    G.fillCircle(138 + dx, 147 + dy, 3, WHITE)
    G.fillCircle(188 + dx, 147 + dy, 3, WHITE)

def eyes(mood, dx=0, dy=0, eye=None):
    # dx/dy shift the pupils (a tilt). eye overrides the mood's own eyes:
    # "closed" = hands over them, "wide" = surprise, "joy" = squeezed happy ^ ^.
    if eye == "closed":
        curve(126, 144, 150, 4, DARK, 3)
        curve(176, 194, 150, 4, DARK, 3)
        return
    if eye == "joy":
        G.fillEllipse(135, 135, 10, 7, CREAM)
        G.fillEllipse(185, 135, 10, 7, CREAM)
        curve(124, 146, 151, -8, DARK, 3)
        curve(174, 196, 151, -8, DARK, 3)
        return
    if eye == "wide":
        G.fillEllipse(135, 135, 12, 9, CREAM)
        G.fillEllipse(185, 135, 12, 9, CREAM)
        G.fillCircle(135 + dx, 148 + dy, 12, DARK)
        G.fillCircle(185 + dx, 148 + dy, 12, DARK)
        G.fillCircle(139 + dx, 144 + dy, 4, WHITE)
        G.fillCircle(189 + dx, 144 + dy, 4, WHITE)
        return
    if mood in ("thriving", "panting"):
        if mood == "thriving":
            G.fillEllipse(135, 135, 11, 8, CREAM)
            G.fillEllipse(185, 135, 11, 8, CREAM)
        _pupils(dx, dy)
        if mood == "panting":                         # sad worried brows
            for ddy in (0, 1):
                G.drawLine(124, 140 + ddy, 146, 132 + ddy, DARK)
                G.drawLine(196, 140 + ddy, 174, 132 + ddy, DARK)
    elif mood == "happy":
        G.fillEllipse(135, 135, 10, 7, CREAM)
        G.fillEllipse(185, 135, 10, 7, CREAM)
        if dx or dy:                                  # a tilt opens the happy ^ ^ into a look
            _pupils(dx, dy, 8)
        else:
            curve(126, 144, 150, -6, DARK, 3)         # happy ^ ^
            curve(176, 194, 150, -6, DARK, 3)
    elif mood == "sleepy":
        curve(126 + dx, 144 + dx, 152 + dy, 5, DARK, 3)   # droopy
        curve(176 + dx, 194 + dx, 152 + dy, 5, DARK, 3)
    else:                                             # yucky: poorly + eye bags
        curve(126 + dx, 144 + dx, 149 + dy, 6, DARK, 3)
        curve(176 + dx, 194 + dx, 149 + dy, 6, DARK, 3)
        curve(128, 142, 143, -3, DARK, 2)
        curve(178, 192, 143, -3, DARK, 2)

def mouth(mood):
    if mood == "thriving":
        curve(138, 182, 180, 9, DARK, 3)
        G.fillTriangle(152, 190, 160, 214, 168, 190, TONGUE)
        G.drawLine(160, 192, 160, 208, 0xc64f6e)
    elif mood == "happy":
        curve(146, 160, 182, 5, DARK, 3)              # Shiba smile
        curve(160, 174, 182, 5, DARK, 3)
    elif mood == "sleepy":
        G.fillEllipse(160, 190, 8, 11, 0x7a3b4a)
    elif mood == "panting":
        curve(145, 175, 182, -3, DARK, 3)             # flat top lip
        G.fillEllipse(160, 191, 15, 12, 0x5b2f3a)
        G.fillTriangle(153, 193, 160, 210, 167, 193, TONGUE)
    else:                                             # yucky: queasy wavy
        curve(141, 159, 188, -5, DARK, 3)
        curve(159, 177, 188, 5, DARK, 3)
        G.fillTriangle(154, 191, 160, 201, 166, 191, 0xcf8c9c)

def extras(mood):
    if mood == "thriving":
        sparkle(60, 80, YELLOW); sparkle(250, 72, YELLOW); heart(150, 60, RED)
    elif mood == "happy":
        sparkle(70, 82, YELLOW); sparkle(244, 86, YELLOW)
    elif mood in ("panting", "yucky"):
        cloud(44, 60, GREY); cloud(248, 56, GREY)
        if mood == "yucky":
            cloud(150, 44, GREY)
            G.fillTriangle(210, 146, 206, 156, 214, 156, SWEAT)  # sweat drop
            G.fillCircle(210, 156, 5, SWEAT)

# ---- text ----
def _font(size):
    # 1 = notes, 2 = labels, 3 = headings. Proper fonts when the build has them.
    if _fonts is None:
        return None
    try:
        return (_fonts.Montserrat14, _fonts.Montserrat18, _fonts.Montserrat24)[size - 1]
    except Exception:
        return None

def label(x, y, text, size=2, color=DARK, bg=None, right=False):
    """Draw text at (x, y); with right=True, x is the right-hand edge."""
    try:
        if bg is None:
            G.setTextColor(color)
        else:
            G.setTextColor(color, bg)
        font = _font(size)
        if font is not None:
            G.setTextSize(1)
            if right:
                G.drawRightString(text, x, y, font)
            else:
                G.drawString(text, x, y, font)
        else:                                         # bitmap fallback: 6 px per char per size
            G.setTextSize(size)
            G.setCursor(x - len(text) * 6 * size if right else x, y)
            G.print(text)
    except Exception as e:
        print("faces: text failed:", e)               # the picture still shows

# ---- whole puppy ----
INK = 0x1a2238

# the same poses, for the shapes fallback: (dx, dy, eye, wag, ears_up)
_SHAPES = {
    "base": {}, "blink": {"eye": "closed"}, "closed": {"eye": "closed"},
    "look_l": {"dx": -7, "dy": 2}, "look_r": {"dx": 7, "dy": 2},
    "wag_up": {"wag": 1}, "wag_dn": {"wag": -1},
    "joy": {"eye": "joy", "ears_up": True},
    "joy_up": {"eye": "joy", "ears_up": True, "wag": 1}, "joy_dn": {"eye": "joy", "ears_up": True, "wag": -1},
    # on a walk: the shapes face can only bob and wag
    "trot_0": {"dy": -4, "wag": 1}, "trot_1": {"wag": -1}, "trot_2": {"dy": -4, "wag": 1},
    "hop_up": {"dy": -8, "eye": "wide", "ears_up": True, "wag": -1}, "hop_dn": {"dy": -4, "eye": "wide", "ears_up": True, "wag": 1},
    # paddling while it's petted: the shapes face has no paws to lift, so only the wag shows
    "paw_l": {"eye": "joy", "ears_up": True}, "paw_r": {"eye": "joy", "ears_up": True},
    "paw_l_up": {"eye": "joy", "ears_up": True, "wag": 1}, "paw_l_dn": {"eye": "joy", "ears_up": True, "wag": -1},
    "paw_r_up": {"eye": "joy", "ears_up": True, "wag": 1}, "paw_r_dn": {"eye": "joy", "ears_up": True, "wag": -1},
    "wide": {"eye": "wide", "ears_up": True}, "sniff": {"dy": -3, "ears_up": True},
    "sniff_in": {"dy": -5, "ears_up": True},
    "shake_a": {"eye": "closed", "ears_up": True, "wag": 1}, "shake_b": {"eye": "closed", "ears_up": False, "wag": -1},
}

def _draw_shapes(mood, dx=0, dy=0, eye=None, wag=0, ears_up=None):
    # the original face, from primitives: what it looks like with no artwork installed
    fur = FUR[mood]
    cream = SICKCREAM if mood == "yucky" else CREAM
    G.fillScreen(SKY[mood])
    ty = -9 * wag
    G.fillCircle(250, 108 + ty, 24, fur)              # curly pompom tail
    G.fillCircle(264, 94 + ty, 12, CREAM)
    ears(mood, fur, ears_up)
    fluff_ring(160, 154, 64, 58, 22, 12, fur)         # fluffy head
    G.fillEllipse(160, 154, 64, 58, fur)
    G.fillEllipse(160, 182, 46, 33, cream)            # cream muzzle + cheeks (urajiro)
    G.fillCircle(120, 184, 26, cream)
    G.fillCircle(200, 184, 26, cream)
    G.fillEllipse(160, 128, 8, 22, cream)             # forehead blaze
    eyes(mood, dx, dy, eye)
    G.fillEllipse(160, 170, 10, 8, DARK)              # nose
    G.fillCircle(157, 167, 3, 0x6b5b55)
    mouth(mood)
    extras(mood)

def _pill(text, x, y, size, sky, right=False, fill=None, ink=INK):
    # a capsule behind text, so it reads over sky, grass or haze alike. Soft white unless
    # a fill is given. The text is drawn WITH the capsule's colour as its background:
    # this firmware's setTextColor defaults the background to black, which is a black box.
    font = _font(size)
    h = 24 if size > 1 else 22
    try:
        if font is not None:
            G.setFont(font)
        w = G.textWidth(text) + 22
    except Exception:
        w = len(text) * 8 + 22
    x0 = x - w if right else x
    if fill is None:
        fill = blend(WHITE, sky, 0.82)
    G.fillRoundRect(x0, y, w, h, h // 2, fill)
    label(x0 + 11, y + 2, text, size, ink, fill)      # 2 px down sits the text mid-capsule
    return x0

# The air score's own colours: the same bands and hues as the AirTrack watch face
# (airtrack-watch, ScorePalette.mc), so a number means the same colour everywhere.
AQ_BANDS = ((80, 0x00C853, INK), (60, 0x8DD600, INK), (40, 0xFFD600, INK), (20, 0xFF8C00, INK), (0, 0xFF1A1A, WHITE))

def aq_colours(score):
    for floor, fill, ink in AQ_BANDS:
        if score >= floor:
            return fill, ink
    return AQ_BANDS[-1][1:]

def _battery(level, powered, sky, right=310, y=212):
    # A battery with no capsule: a pale halo all round it so it stands out on grass, haze
    # or blanket alike. Green, amber under half, red under a fifth; a bolt on USB power.
    # level is 0-100, or None if it can't be read.
    bw, bh = 32, 16
    bx, by = right - bw - 3, y
    halo = blend(WHITE, sky, 0.9)
    G.fillRoundRect(bx - 2, by - 2, bw + 4, bh + 4, 6, halo)   # a thin pale outline that hugs
    G.fillRoundRect(bx + bw - 2, by + 2, 7, bh - 4, 3, halo)   # the body and the nub: a sticker edge
    G.fillRoundRect(bx, by, bw, bh, 4, INK)                    # body
    G.fillRoundRect(bx + bw, by + 4, 3, bh - 8, 1, INK)        # nub
    G.fillRoundRect(bx + 2, by + 2, bw - 4, bh - 4, 2, WHITE)  # the empty inside
    if level is not None:
        colour = 0x00A650 if level > 50 else 0xE8A200 if level > 20 else 0xE0362C
        fw = max(3, (bw - 6) * max(0, min(100, level)) // 100)
        G.fillRoundRect(bx + 3, by + 3, fw, bh - 6, 1, colour)
    if powered:                                                # a bolt across the middle
        cx, cy = bx + bw // 2, by + bh // 2
        G.fillTriangle(cx + 2, cy - 7, cx - 5, cy + 1, cx + 1, cy + 1, INK)
        G.fillTriangle(cx - 2, cy + 7, cx + 5, cy - 1, cx - 1, cy - 1, INK)
    return bx - 2

def _hearts(t, sky, lying):
    # three hearts, one after another: each fades in, drifts up about 60 px, fades out
    spots = ((212, 168, 5), (240, 150, 4), (218, 132, 5)) if lying else ((58, 170, 5), (80, 150, 4), (50, 130, 5))
    for i, (x, y, r) in enumerate(spots):
        p = (t - i * 0.16) / 0.68                     # this heart's own 0..1
        if p <= 0 or p >= 1:
            continue
        alpha = p / 0.18 if p < 0.18 else (1 - p) / 0.35 if p > 0.65 else 1
        heart(x, int(y - 62 * p), blend(0xF0627C, sky, alpha), r)

SNIFF_BUTTON = (27, 213, 19)             # cx, cy, r: the round Sniff button, below the paw
# Two columns of round buttons, the grown-up ones at the top: sound and chart. They are
# round like the paw, the book and the shelf so the screen has one kind of button; the
# top line was tried (6 Oct 2026) and clashed with its ears. The battery sits under it
# mood, top left, out of everyone's way.
SOUND_BUTTON = (27, 121, 19)            # cx, cy, r: sound on / off, above the paw
CHART_BUTTON = (293, 121, 19)           # ... and the charts, above the book
BATTERY_AT = (8 + 35, 38)               # the battery's right edge and top, under its mood

def in_chart_button(pos):
    return _in_round(pos, CHART_BUTTON, 0)      # a grown-up's button: no slack

def in_sound_button(pos):
    return _in_round(pos, SOUND_BUTTON, 0)

def _chart_button():
    cx, cy, r = CHART_BUTTON
    G.fillCircle(cx, cy, r + 2, WHITE)
    G.fillCircle(cx, cy, r, 0x2BA59A)
    for i, bar in enumerate((7, 13, 10)):                  # three little bars
        G.fillRoundRect(cx - 10 + i * 7, cy + 7 - bar, 5, bar, 1, WHITE)

def _sound_button(muted):
    # a little speaker; muted, the button goes grey with a red line through it
    cx, cy, r = SOUND_BUTTON
    fill = 0x8A96A3 if muted else 0x5B7BA0
    G.fillCircle(cx, cy, r + 2, WHITE)
    G.fillCircle(cx, cy, r, fill)
    sx = cx - 3
    G.fillRect(sx - 8, cy - 3, 5, 6, WHITE)                # the speaker's body...
    G.fillTriangle(sx - 4, cy - 3, sx + 2, cy - 9, sx + 2, cy + 9, WHITE)   # ... and cone
    G.fillTriangle(sx - 4, cy + 3, sx + 2, cy + 9, sx + 2, cy - 9, WHITE)
    if muted:
        for d in (-1, 0, 1):
            G.drawLine(cx - 11 + d, cy + 11, cx + 11 + d, cy - 11, 0xE0362C)
    else:                                                  # two sound waves
        for rr in (6, 10):
            G.drawCircle(sx, cy, rr, WHITE)
        G.fillRect(sx - 12, cy - 12, 13, 25, fill)         # keep just the arcs to the right
        G.fillRect(sx - 8, cy - 3, 5, 6, WHITE)
        G.fillTriangle(sx - 4, cy - 3, sx + 2, cy - 9, sx + 2, cy + 9, WHITE)
        G.fillTriangle(sx - 4, cy + 3, sx + 2, cy + 9, sx + 2, cy - 9, WHITE)

# ---- going for a walk ----
WALK_BUTTON = (27, 167, 19)             # cx, cy, r: the round paw button (a house during a walk), above Sniff
SHELF_BUTTON = (293, 213, 19)           # ... and the one that opens its shelf of finds
BOOK_BUTTON = (293, 167, 19)            # ... and, above it, its book of air facts

def _in_round(pos, button, slack=6):
    cx, cy, r = button
    return pos is not None and (pos[0] - cx) ** 2 + (pos[1] - cy) ** 2 <= (r + slack) ** 2

def in_walk_button(pos):
    return _in_round(pos, WALK_BUTTON, 3)

def in_shelf_button(pos):
    return _in_round(pos, SHELF_BUTTON, 3)

def in_book_button(pos):
    return _in_round(pos, BOOK_BUTTON, 3)

def _round_button(button, fill, icon):
    cx, cy, r = button
    G.fillCircle(cx, cy, r + 2, WHITE)
    G.fillCircle(cx, cy, r, fill)
    if icon == "paw":
        G.fillEllipse(cx, cy + 4, 7, 5, WHITE)
        for dx, dy in ((-8, -3), (-3, -8), (3, -8), (8, -3)):
            G.fillCircle(cx + dx, cy + dy, 3, WHITE)
    elif icon == "home":
        G.fillTriangle(cx - 12, cy, cx + 12, cy, cx, cy - 12, WHITE)
        G.fillRect(cx - 9, cy, 18, 10, WHITE)
        G.fillRect(cx - 3, cy + 3, 6, 7, fill)                 # the door
    elif icon == "book":                                       # an open book: two pages and a spine
        G.fillRoundRect(cx - 12, cy - 8, 11, 16, 2, WHITE)
        G.fillRoundRect(cx + 1, cy - 8, 11, 16, 2, WHITE)
        for dy in (-4, 0, 4):
            G.fillRect(cx - 10, cy + dy, 7, 1, fill)
            G.fillRect(cx + 3, cy + dy, 7, 1, fill)
    else:                                                      # the shelf: four compartments
        G.fillRoundRect(cx - 10, cy - 10, 20, 20, 3, WHITE)
        for dx in (-7, 1):
            for dy in (-7, 1):
                G.fillRect(cx + dx, cy + dy, 6, 6, fill)

# The lead runs from the ring on its collar and sags away to whoever is holding it. The
# collar rides on its body, so where it starts depends on the mood's slump and on how far
# the pose lifts it: the numbers mirror design/moods.html (headDy, lift, trotStep, hop).
_COLLAR_DROP = {"sleepy": 7, "panting": 10}
_POSE_LIFT = {"trot_0": (7, 3), "trot_2": (7, 3), "trot_1": (2, 1), "hop_up": (14, 5), "hop_dn": (9, 2)}   # (well, unwell)
LEAD = 0xE8546A

def _lead(mood, pose):
    well = mood in ("thriving", "happy")
    lift = _POSE_LIFT[pose][0 if well else 1] if pose in _POSE_LIFT else (9 if mood == "thriving" else 0)
    y0 = 152 + _COLLAR_DROP.get(mood, 0) - lift
    pts = []
    for i in range(27):                                        # a quadratic curve, as beads
        t = i / 26
        pts.append((int((1 - t) * (1 - t) * 199 + 2 * (1 - t) * t * 262 + t * t * 324),
                    int((1 - t) * (1 - t) * y0 + 2 * (1 - t) * t * (y0 + 52) + t * t * (y0 - 12))))
    for x, y in pts:
        G.fillCircle(x, y, 4, DARK)
    for x, y in pts:
        G.fillCircle(x, y, 2, LEAD)
    G.fillCircle(199, y0, 5, DARK)
    G.fillCircle(199, y0, 3, YELLOW)

BADGE = (54, 108)                       # where it holds up a find

def _badge(key, stage):
    # stage 0 and 1: the bubble popping open. 2: the find itself, with sparkles.
    x, y = BADGE
    r = (12, 23, 31)[min(stage, 2)]
    G.fillCircle(x, y, r + 3, DARK)
    G.fillCircle(x, y, r, WHITE)
    if stage >= 2:
        _find(key, x, y)
        for i in range(3):                                     # the ring again: the picture's corners nibble it
            G.drawCircle(x, y, r + i, DARK)
        sparkle(20, 78, YELLOW)
        sparkle(92, 82, YELLOW)
        sparkle(88, 140, WHITE)

CALLOUT = (10, 146, 300, 88)            # x, y, w, h: the big bubble it explains things in

def callout_lines(words, width):
    """Lay words out in lines no wider than `width`: [[(word, x), ...], ...]. Worked out
    for the whole text at once, so a word never jumps as the ones after it appear."""
    font = _font(2)
    lines, line, x = [], [], 0
    for word in words:
        try:
            if font is not None:
                G.setFont(font)
            w = G.textWidth(word)
        except Exception:
            w = len(word) * 10
        if line and x + w > width:
            lines.append(line)
            line, x = [], 0
        line.append((word, x))
        x += w + 6
    if line:
        lines.append(line)
    return lines

def _callout(text, shown, more):
    # text: one page of what it's saying. shown: how many of its words have appeared so
    # far (None = all). Once they all have, a small arrow says "tap": onwards if there's
    # more to come, or a tick-shaped full stop if that was the last page.
    x, y, w, h = CALLOUT
    G.fillTriangle(150, y + 2, 170, y + 2, 160, y - 7, WHITE)
    G.fillRoundRect(x, y, w, h, 14, WHITE)
    words = text.split(" ")
    n = len(words) if shown is None else min(shown, len(words))
    i = 0
    for row, line in enumerate(callout_lines(words, w - 28)):
        for word, wx in line:
            if i < n:
                label(x + 14 + wx, y + 5 + row * 20, word, 2, INK, WHITE)
            i += 1
    if n >= len(words):
        ax, ay = x + w - 20, y + h - 14
        if more:
            G.fillTriangle(ax - 5, ay - 6, ax - 5, ay + 6, ax + 6, ay, 0xF28C28)     # onwards
        else:
            G.fillCircle(ax, ay, 5, 0xF28C28)                                        # that's all

def _found_count(n):
    # during a walk, in the chart button's place: how many finds so far
    cx, cy, r = CHART_BUTTON
    G.fillCircle(cx, cy, r + 2, WHITE)
    G.fillCircle(cx, cy, r, 0x6DBF5B)
    G.fillEllipse(cx, cy - 7, 7, 4, WHITE)                     # a leaf
    G.fillRect(cx - 6, cy - 8, 12, 1, 0x3B2A22)
    G.setTextColor(WHITE, 0x6DBF5B)
    if _font(1) is not None:
        G.drawCenterString(str(n), cx, cy - 1, _font(1))

def in_sniff_button(pos):
    """Was that touch on the Sniff button? Its own circle, clear of the paw above it."""
    cx, cy, r = SNIFF_BUTTON
    return pos is not None and (pos[0] - cx) ** 2 + (pos[1] - cy) ** 2 <= (r + 3) ** 2

def _sniff_button(state):
    # a round button in the same style as the paw, the shelf and the book, with a nose
    # on it. "ready": bright. "busy": it's sniffing now, so it's dimmed.
    cx, cy, r = SNIFF_BUTTON
    fill = 0xC96A12 if state == "busy" else 0xF28C28
    G.fillCircle(cx, cy, r + 2, WHITE)
    G.fillCircle(cx, cy, r, fill)
    G.fillEllipse(cx, cy + 1, 9, 7, 0x3B2A22)                  # the nose, the dark oval off its own face
    G.fillEllipse(cx - 3, cy - 2, 3, 2, blend(WHITE, 0x3B2A22, 0.55))
    for side in (-1, 1):                                       # two little sniff marks
        G.drawLine(cx + side * 13, cy - 7, cx + side * 15, cy - 11, WHITE)
        G.drawLine(cx + side * 15, cy - 3, cx + side * 18, cy - 5, WHITE)

def _speech(text, sky):
    # what it says about the air right here: a white bubble across the bottom with a
    # little tail up towards it. It takes the place of the button and the note.
    font = _font(2)
    try:
        if font is not None:
            G.setFont(font)
        w = min(304, G.textWidth(text) + 28)
    except Exception:
        w = min(304, len(text) * 10 + 28)
    x, y, h = (320 - w) // 2, 204, 30
    G.fillTriangle(150, y + 2, 170, y + 2, 160, y - 9, WHITE)
    G.fillRoundRect(x, y, w, h, 12, WHITE)
    G.setTextColor(INK, WHITE)
    if font is not None:
        G.setTextSize(1)
        G.drawCenterString(text, 160, y + 5, font)
    else:
        label(x + 14, y + 8, text, 1, INK, WHITE)

def draw_face(mood, pose="base", hearts=None, readout=None, note="", muted=False, battery=None,
              sniff=None, speech=None, charts=False, walk=None, badge=None, callout=None, sound=False):
    """Compose one whole frame and push it.

    pose is a name from the design's pose table (see _SHAPES for the list). hearts is the
    progress, 0 to 1, of the hearts that float up when it's patted (None = no hearts).
    readout is the last air score, colour-coded by its band (the same band as its mood).
    note is a quiet status line, battery a (level, powered) pair. sound shows the sound
    button on the top line, and muted is its state.
    sniff is the Sniff button's state ("ready" or "busy"; None hides it). charts shows the chart button. speech is a line it's saying; while it shows it replaces the button and the note.
    walk is None (no walk buttons), "ready" (the paw and shelf buttons) or the number of
    finds so far on the walk it's on (it wears its lead, the paw becomes a house, and the
    poorly dog is up out of bed). badge is (find, stage): the find it's holding up.
    callout is (text, words shown so far, more pages to come): the big bubble it explains
    things in, which takes the place of everything along the bottom. The sound button, the
    chart button (the walk's find count during a walk) and the battery are drawn after the
    pills: the buttons in two columns at the sides, the battery under its mood.
    """
    sky = SKY[mood]
    lying = False
    walking = walk is not None and walk != "ready"
    if _use_mood(mood):
        lying = mood in _layout.get("lying", ())
        art = None
        if lying and walking:
            lying, art = False, mood + "_walk"
        x, y = _layout["lie" if lying else "sit"][:2]
        _bg.push(0, 0)
        png = _pose_png(mood, pose, art)
        if png:
            G.drawPng(png, x, y)
    else:
        _draw_shapes(mood, **_SHAPES.get(pose, {}))
    if walking:
        _lead(mood, pose)
    if hearts is not None:
        _hearts(hearts, sky, lying)
    if badge is not None:
        _badge(badge[0], badge[1])
    _pill(LABELS[mood], 8, 8, 2, sky)
    if readout is not None:
        fill, ink = aq_colours(readout)
        _pill("AQ %d" % readout, 312, 8, 2, sky, right=True, fill=fill, ink=ink)
    if battery is not None:
        _battery(battery[0], battery[1], sky, right=BATTERY_AT[0], y=BATTERY_AT[1])
    if callout is not None:
        _callout(callout[0], callout[1], callout[2])
        flush()
        return
    if speech:
        _speech(speech, sky)
        flush()
        return
    if sound:
        _sound_button(muted)
    if walking:
        _found_count(walk)
    elif charts:
        _chart_button()
    if sniff is not None:
        _sniff_button(sniff)
    if walk is not None:
        _round_button(WALK_BUTTON, 0xF28C28, "home" if walking else "paw")
        if not walking:
            _round_button(SHELF_BUTTON, 0x8A6A4A, "shelf")
            _round_button(BOOK_BUTTON, 0x2F80ED, "book")
    if note:
        if walk is not None or sniff is not None:
            _pill(note, 312, 36, 1, sky, right=True)         # the buttons have the left: under the AQ score
        else:
            _pill(note, 8, 210, 1, sky)
    flush()

# ---- the clock: stood on its edge ----
# Its own canvas, the size of the screen the way it's now turned (portrait when it
# stands on a short edge), drawn once a minute. G is pointed at it while the clock is up.
_clock = None
_clock_size = (320, 240)
_rotation_home = None

def clock_begin(turn):
    """Turn the display for the edge it's on and make the clock's canvas. turn is
    quarter-turns clockwise from its usual way up (0-3); odd turns are portrait."""
    global _clock, _clock_size, _rotation_home, G
    if _rotation_home is None:
        try:
            _rotation_home = int(M5.Lcd.getRotation())
        except Exception:
            _rotation_home = 1                # the CoreS3's usual landscape
    portrait = turn % 2 == 1
    try:
        M5.Lcd.setRotation((_rotation_home + turn) % 4)
    except Exception as e:
        print("faces: can't turn the screen:", e)
        portrait = False
    _clock_size = (240, 320) if portrait else (320, 240)
    try:
        _clock = M5.Lcd.newCanvas(_clock_size[0], _clock_size[1], 16, True)
        G = _clock
    except Exception as e:
        print("faces: no clock canvas, drawing direct:", e)
        _clock = None
        G = M5.Lcd

def clock_end():
    """Back to its usual canvas and the usual way up."""
    global _clock, G
    try:
        if _clock is not None:
            _clock.delete()
    except Exception:
        pass
    _clock = None
    G = _canvas if _canvas is not None else M5.Lcd
    try:
        M5.Lcd.setRotation(_rotation_home if _rotation_home is not None else 1)
    except Exception:
        pass
    _png.clear()

def _clock_flush():
    if _clock is not None:
        _clock.push(0, 0)
    elif _canvas is not None:
        _canvas.push(0, 0)

CLOCK_FACE = 0xFFFFFF
RING_NONE = 0xC9D3DA                    # an hour the forecast hasn't got

def _ring_colour(score):
    return RING_NONE if score is None else aq_colours(score)[0]

def _wedge(cx, cy, r0, r1, a0, a1, colour, steps=5):
    # a slice of ring between radii r0 and r1, from angle a0 to a1 (degrees, clockwise
    # from 12 o'clock), as a fan of quads: M5GFX's fillArc isn't in every build
    pts0, pts1 = [], []
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps - 90)
        pts0.append((cx + r0 * math.cos(a), cy + r0 * math.sin(a)))
        pts1.append((cx + r1 * math.cos(a), cy + r1 * math.sin(a)))
    for i in range(steps):
        x0, y0 = pts0[i]; x1, y1 = pts0[i + 1]; x2, y2 = pts1[i]; x3, y3 = pts1[i + 1]
        G.fillTriangle(int(x0), int(y0), int(x1), int(y1), int(x2), int(y2), colour)
        G.fillTriangle(int(x1), int(y1), int(x3), int(y3), int(x2), int(y2), colour)

def _hand(cx, cy, angle, length, width, colour):
    # a tapered hand: a triangle from a short base at the centre to the tip
    a = math.radians(angle - 90)
    tx, ty = cx + length * math.cos(a), cy + length * math.sin(a)
    px, py = -math.sin(a) * width / 2, math.cos(a) * width / 2
    G.fillTriangle(int(cx + px), int(cy + py), int(cx - px), int(cy - py), int(tx), int(ty), colour)
    G.fillCircle(cx, cy, int(width / 2) + 1, colour)

def _clock_sprite(mood, pose, x, y):
    """Its small self for the clock face; the shapes face can't shrink, so without
    artwork it's a plain token."""
    png = _pose_png(mood, pose, "clock/" + mood) if _canvas is not None or _clock is not None else None
    if png:
        G.drawPng(png, x, y)
    else:
        G.fillCircle(x + 35, y + 45, 24, FUR[mood])
        G.fillCircle(x + 27, y + 40, 3, DARK)
        G.fillCircle(x + 43, y + 40, 3, DARK)

def draw_clock(hour, minute, ring, mood, pose="base", sky=None, date_text="", place=None,
               readout=None, night=False, speech=None):
    """The clock: a dial with twelve hourly air segments around it, this hour under the
    hour hand. hour and minute are local time (hour None = the clock isn't set yet).
    ring is twelve scores from this hour on (None = unknown). mood and pose draw it
    small at the side; sky is its background. speech is a line in a bubble (the
    morning's). place is the forecast's place name, or whatever's worth saying there."""
    w, h = _clock_size
    portrait = h > w
    sky = sky if sky is not None else SKY[mood]
    back = blend(0x1B2638, sky, 0.85) if night else sky
    G.fillScreen(back)
    if portrait:
        cx, cy, r = 120, 104, 80
    else:
        cx, cy, r = 108, 120, 84
    outer, inner = r + 16, r + 4
    # the ring: this hour under the hour hand, the next eleven clockwise
    if hour is None:
        base_angle = 0
    else:
        base_angle = ((hour % 12) + minute / 60.0) * 30
    for i in range(12):
        a0 = base_angle + i * 30 - minute / 60.0 * 30     # segment i covers one whole hour
        _wedge(cx, cy, inner, outer, a0 + 1, a0 + 29, _ring_colour(ring[i] if i < len(ring) else None))
    # the dial
    G.fillCircle(cx, cy, r, DARK)
    G.fillCircle(cx, cy, r - 2, CLOCK_FACE)
    for i in range(12):
        a = math.radians(i * 30 - 90)
        big = i % 3 == 0
        x0, y0 = cx + (r - 12) * math.cos(a), cy + (r - 12) * math.sin(a)
        x1, y1 = cx + (r - 5) * math.cos(a), cy + (r - 5) * math.sin(a)
        for d in ((0, 0), (1, 0), (0, 1)) if big else ((0, 0),):
            G.drawLine(int(x0) + d[0], int(y0) + d[1], int(x1) + d[0], int(y1) + d[1], DARK)
    if hour is not None:
        _hand(cx, cy, (hour % 12 + minute / 60.0) * 30, r * 0.55, 9, DARK)
        _hand(cx, cy, minute * 6, r * 0.82, 6, DARK)
        G.fillCircle(cx, cy, 4, 0xF28C28)
    else:
        label(cx - 44, cy - 10, "Waiting for", 1, blend(DARK, CLOCK_FACE, 0.6), CLOCK_FACE)
        label(cx - 30, cy + 6, "the time", 1, blend(DARK, CLOCK_FACE, 0.6), CLOCK_FACE)
    # the time in words, the date, the pet, the air now and where
    ink = blend(WHITE, back, 0.9) if night else INK
    text = "--:--" if hour is None else "%02d:%02d" % (hour, minute)
    if portrait:
        label(14, 210, text, 3, ink, back)
        if date_text:
            label(14, 240, date_text, 1, blend(ink, back, 0.7), back)
        if place:
            label(14, 258, _fit(place.split(",")[0], 120), 1, blend(ink, back, 0.7), back)
        if readout is not None:
            fill, pin = aq_colours(readout)
            _pill("AQ %d" % readout, 14, 282, 1, back, fill=fill, ink=pin)
        sx, sy = 156, 216
    else:
        label(226, 18, text, 3, ink, back)
        if date_text:
            label(226, 48, date_text, 1, blend(ink, back, 0.7), back)
        sx, sy = 236, 70
        if readout is not None:
            fill, pin = aq_colours(readout)
            _pill("AQ %d" % readout, 226, 176, 1, back, fill=fill, ink=pin)
        if place:
            label(226, 204, _fit(place.split(",")[0], 90), 1, blend(ink, back, 0.7), back)
    if mood == "yucky":
        sx -= 20                                               # it lies down: a wider picture
    _clock_sprite(mood, pose, sx, sy)
    if speech:
        _clock_speech(speech)
    _clock_flush()

def _clock_speech(text):
    # its morning line: a bubble along the bottom in the smaller font, since a line
    # about the day runs longer than a sniff's verdict
    w, h = _clock_size
    font = _font(1)
    try:
        if font is not None:
            G.setFont(font)
        tw = min(w - 12, G.textWidth(text) + 24)
    except Exception:
        tw = min(w - 12, len(text) * 8 + 24)
    x, y = (w - tw) // 2, h - 32
    G.fillRoundRect(x, y, tw, 26, 12, WHITE)
    G.setTextColor(INK, WHITE)
    if font is not None:
        G.setTextSize(1)
        G.drawCenterString(text, w // 2, y + 5, font)
    else:
        label(x + 12, y + 6, text, 1, INK, WHITE)

BOOK_BACK = 0xDCEBFA
BOOK_ROWS = (36, 30, 26)                # first row's y, the step between rows, a row's height
BOOK_COLS = ((11, 146), (163, 146))     # x and width of the two columns

PANEL_CLOSE = (298, 19, 13)             # cx, cy, r of the X that shuts the book and the shelf
BOOK_CLOSE = PANEL_CLOSE

def in_panel_close(pos):
    """Was that touch on a panel's X? Generous: the whole top-right corner counts."""
    return pos is not None and pos[0] >= PANEL_CLOSE[0] - 28 and pos[1] <= PANEL_CLOSE[1] + 17

in_book_close = in_panel_close

def _close_x(back):
    cx, cy, r = PANEL_CLOSE
    G.fillCircle(cx, cy, r, INK)
    for d in (-1, 0, 1):                                       # a thick white X
        G.drawLine(cx - 5 + d, cy - 5, cx + 5 + d, cy + 5, WHITE)
        G.drawLine(cx - 5 + d, cy + 5, cx + 5 + d, cy - 5, WHITE)
    return cx - r - 8                                          # where a count can end

def book_row_at(pos, count=12):
    """Which fact in its book was touched: its index in book order, or None."""
    if pos is None:
        return None
    y0, step, h = BOOK_ROWS
    per = (count + 1) // 2
    for col, (x, w) in enumerate(BOOK_COLS):
        if x <= pos[0] < x + w:
            row = (pos[1] - y0) // step
            if 0 <= row < per and (pos[1] - y0) % step < h + 2 and col * per + row < count:
                return col * per + row
    return None

def draw_book(titles, heard):
    """Its book of air facts: titles is [(key, title), ...] in book order, heard the keys
    the child has been told. A fact the child has heard can be tapped to hear it again; the
    rest are question marks, so they can see there is more to find out. An X top-right shuts it."""
    G.fillScreen(BOOK_BACK)
    label(12, 8, "My air facts", 2, INK, BOOK_BACK)
    label(_close_x(BOOK_BACK), 12, "%d of %d" % (len([k for k, _ in titles if k in heard]), len(titles)), 1,
          blend(INK, BOOK_BACK, 0.6), BOOK_BACK, right=True)
    y0, step, h = BOOK_ROWS
    per = (len(titles) + 1) // 2
    for i, (key, title) in enumerate(titles):
        x, w = BOOK_COLS[i // per]
        y = y0 + (i % per) * step
        known = key in heard
        fill = WHITE if known else blend(WHITE, BOOK_BACK, 0.45)
        G.fillRoundRect(x, y, w, h, 8, fill)
        if known:
            G.fillCircle(x + 12, y + h // 2, 4, 0x2F80ED)
            label(x + 22, y + 5, _fit(title, w - 26), 1, INK, fill)
        else:
            label(x + 22, y + 5, "? ? ?", 1, blend(INK, fill, 0.35), fill)
    label(12, 220, "Tap a fact to hear it again.", 1, blend(INK, BOOK_BACK, 0.6), BOOK_BACK)
    flush()

SHELF_BACK = 0xEAD9BC

SHELF_CELL = (11, 38, 70, 60, 76, 66)   # first cell's x, y, a cell's w, h, the column and row steps

def shelf_cell_at(pos, count=12):
    """Which compartment was touched: its index in shelf order, or None."""
    if pos is None:
        return None
    x0, y0, w, h, dx, dy = SHELF_CELL
    col, row = (pos[0] - x0) // dx, (pos[1] - y0) // dy
    if 0 <= col < 4 and 0 <= row < 3 and (pos[0] - x0) % dx < w + 3 and (pos[1] - y0) % dy < h + 3:
        return row * 4 + col if row * 4 + col < count else None
    return None

# Tapped, a find pops: it jumps out of its compartment with a burst of sparkles and
# settles back. Frame by frame: how high the picture sits, and the sparkles around it
# (as offsets from the cell's centre, and a colour).
POP = (
    (-5, ()),
    (-11, ((-26, -14, YELLOW), (24, -18, YELLOW))),
    (-13, ((-28, -10, YELLOW), (26, -16, YELLOW), (-18, 22, WHITE), (22, 20, YELLOW), (0, -30, WHITE))),
    (-7, ((-30, -4, YELLOW), (28, -8, WHITE))),
    (-1, ()),
)
WOBBLE = (-3, 3, -2, 1, 0)              # an unfound outline shivers instead: "not yet"

def draw_shelf(order, counts, fresh=(), pop=None):
    """Its shelf: one compartment per find, four to a row, with a count once there's more
    than one. Not found yet = a faint outline. fresh = the ones just brought home, picked
    out in gold. Every other compartment has the same plain edge: a gold edge along the
    rarest row was tried and looked like a mistake on the device. An X top-right shuts it.
    pop = (find, frame): that find mid-pop (frames 0 to len(POP) - 1), or mid-wobble if
    it hasn't got it."""
    G.fillScreen(SHELF_BACK)
    label(12, 8, "My finds", 2, INK, SHELF_BACK)
    label(_close_x(SHELF_BACK), 12, "%d of %d" % (len([k for k in order if counts.get(k)]), len(order)), 1,
          blend(INK, SHELF_BACK, 0.6), SHELF_BACK, right=True)
    for j, key in enumerate(order):
        x, y = 11 + (j % 4) * 76, 38 + (j // 4) * 66
        n = counts.get(key, 0)
        edge = 0xF2A300 if key in fresh else 0xDCC8A6
        G.fillRoundRect(x, y, 70, 60, 9, edge)
        inset = 4 if key in fresh else 2
        G.fillRoundRect(x + inset, y + inset, 70 - 2 * inset, 60 - 2 * inset, 9 - inset, WHITE)
        lift, shake, stars = 0, 0, ()
        if pop is not None and pop[0] == key:
            if n:
                lift, stars = POP[min(pop[1], len(POP) - 1)]
            else:
                shake = WOBBLE[min(pop[1], len(WOBBLE) - 1)]
        _find(key, x + 35 + shake, y + 29 + lift, ghost=not n)
        if n > 1:
            label(x + 64, y + 40, str(n), 1, INK, WHITE, right=True)
        for sx, sy, colour in stars:
            sparkle(x + 35 + sx, y + 29 + sy, colour)
    flush()

def draw_walk_done(minutes, steps, best, finds, mood):
    """The end of a walk: how long, how far, the best air, and what it found.
    finds is [(find, how many), ...]."""
    sky = SKY[mood]
    G.fillScreen(sky)
    G.fillRect(0, 204, 320, 36, blend(0x7CCB6A, sky, 0.55))
    G.fillRoundRect(16, 12, 288, 196, 16, WHITE)
    soft = blend(INK, WHITE, 0.6)
    label(34, 22, "Walk done!", 3, INK, WHITE)
    for dx, dy in ((-8, -3), (-3, -8), (3, -8), (8, -3)):       # a paw print
        G.fillCircle(274 + dx, 36 + dy, 3, 0xE8973F)
    G.fillEllipse(274, 40, 7, 5, 0xE8973F)
    label(34, 58, "Time", 1, soft, WHITE)
    label(286, 58, "%d minute%s" % (minutes, "" if minutes == 1 else "s"), 1, INK, WHITE, right=True)
    label(34, 80, "Paw steps", 1, soft, WHITE)
    label(286, 80, str(steps), 1, INK, WHITE, right=True)
    label(34, 102, "Best air", 1, soft, WHITE)
    if best is None:
        label(286, 102, "no sniffs", 1, INK, WHITE, right=True)
    else:
        fill, ink = aq_colours(best)
        G.fillRoundRect(240, 99, 46, 22, 11, fill)
        G.setTextColor(ink, fill)
        if _font(1) is not None:
            G.drawCenterString(str(best), 263, 102, _font(1))
    G.fillRect(34, 128, 252, 2, blend(INK, WHITE, 0.12))
    if finds:
        label(34, 136, "I found", 1, soft, WHITE)
        shown = finds[-4:][::-1]                                # the rarest four, best first
        for j, (key, n) in enumerate(shown):
            x = 54 + j * 66
            _find(key, x, 180)
            label(x + 22, 172, "x%d" % n, 1, INK, WHITE)
    else:
        label(34, 136, "Nothing this time.", 1, soft, WHITE)
        label(34, 158, "Walk a bit further and", 1, soft, WHITE)
        label(34, 176, "I'll sniff something out!", 1, soft, WHITE)
    label(160 - 62, 216, "Tap to see my shelf", 1, INK, blend(0x7CCB6A, sky, 0.55))
    flush()

TIPS_BUTTON = (208, 4, 98, 26)          # on the details screen: show the first-time explanations again
SETUP_BUTTON = (120, 4, 82, 26)         # ... and setup mode: Wi-Fi, the phone's hotspot, pairing

def in_setup_button(pos):
    x, y, w, h = SETUP_BUTTON
    return pos is not None and x - 6 <= pos[0] < TIPS_BUTTON[0] - 16 and pos[1] <= y + h + 14
                                        # (the sound button was here until 6 Oct 2026; it's on the main screen now)

def in_tips_button(pos):
    """Was that touch on the tips button? Generous: the whole top-right corner counts."""
    x, y, w, h = TIPS_BUTTON
    return pos is not None and pos[0] >= x - 16 and pos[1] <= y + h + 14

def draw_status(title, rows, sky, muted=False, footer="Tap anywhere else to go back", tips=None):
    """The details screen: a title, a Reset tips button, and label / value rows.
    tips: None hides the tips button; True = some first-time explanations have been seen
    (the button offers to show them again); False = they're all still to come."""
    back = blend(WHITE, sky, 0.9)
    G.fillScreen(back)
    label(14, 8, title, 2, INK, back)
    x, y, w, h = SETUP_BUTTON
    G.fillRoundRect(x, y, w, h, h // 2, 0x5B7BA0)
    G.setTextColor(WHITE, 0x5B7BA0)
    if _font(1) is not None:
        G.drawCenterString("Set up", x + w // 2, y + 5, _font(1))
    if tips is not None:
        x, y, w, h = TIPS_BUTTON
        fill = 0x2F80ED if tips else blend(INK, back, 0.3)
        G.fillRoundRect(x, y, w, h, h // 2, fill)
        G.setTextColor(WHITE, fill)
        if _font(1) is not None:
            G.drawCenterString("Reset tips" if tips else "Tips ready", x + w // 2, y + 5, _font(1))
    G.fillRect(14, 33, 292, 1, blend(INK, back, 0.25))
    y = 38
    for name, value in rows:
        label(14, y, name, 1, blend(INK, back, 0.6), back)
        label(VALUE_X, y, _fit(value, 306 - VALUE_X), 1, INK, back)
        y += 15
    label(14, 222, footer, 1, blend(INK, back, 0.55), back)
    flush()

VALUE_X = 112

def _fit(text, width):
    # shorten to fit, with dots: a clipped value is worse than a shortened one
    try:
        font = _font(1)
        if font is not None:
            G.setFont(font)
        if G.textWidth(text) <= width:
            return text
        while len(text) > 4 and G.textWidth(text + "...") > width:
            text = text[:-1]
        return text.rstrip(" ,") + "..."
    except Exception:
        return text

# ---- charts ----
# Three pages of history, on a plain light card. Marks use the watch's light-background
# palette (the bright one washes out on white). Colour is never the only cue: bars also
# have height and a value label, and the calendar has a key.
CHART_BANDS = ((80, 0x00AA00), (60, 0x55AA00), (40, 0xAAAA00), (20, 0xAA5500), (0, 0xAA0000))
PLOT_L, PLOT_R, PLOT_T, PLOT_B = 34, 308, 46, 190
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")

def chart_colour(score):
    for floor, colour in CHART_BANDS:
        if score >= floor:
            return colour
    return CHART_BANDS[-1][1]

def _chart_frame(title, right_text, sky, page, pages, demo):
    back = blend(WHITE, sky, 0.9)
    muted = blend(INK, back, 0.6)
    G.fillScreen(back)
    label(14, 8, title, 2, INK, back)
    if demo:
        right_text = (right_text + "  " if right_text else "") + "(demo data)"
    if right_text:
        label(306, 12, right_text, 1, muted, back, right=True)
    for i in range(pages):                                   # which page of how many
        G.fillCircle(160 - (pages - 1) * 7 + i * 14, 231, 3, INK if i == page else blend(INK, back, 0.25))
    return back, muted

def _axes(back, muted):
    # quiet horizontal rules at the band edges, with their values; the baseline a touch firmer
    for v in (20, 40, 60, 80, 100):
        y = PLOT_B - (PLOT_B - PLOT_T) * v // 100
        G.fillRect(PLOT_L, y, PLOT_R - PLOT_L, 1, blend(INK, back, 0.12))
        label(PLOT_L - 6, y - 7, str(v), 1, muted, back, right=True)
    G.fillRect(PLOT_L, PLOT_B, PLOT_R - PLOT_L, 1, blend(INK, back, 0.45))

def _bar(x, w, value):
    # rounded at the data end, square on the baseline
    h = max(2, int((PLOT_B - PLOT_T) * value / 100))
    colour = chart_colour(value)
    r = min(3, w // 2, h)
    G.fillRoundRect(x, PLOT_B - h, w, h, r, colour)
    if h > r:
        G.fillRect(x, PLOT_B - h + r, w, h - r, colour)

def _mean(values):
    got = [v for v in values if v is not None]
    return sum(got) / len(got) if got else None

def _nothing(back, muted, text):
    G.drawCenterString(text, 160, 108, _font(1)) if _font(1) is not None else label(60, 108, text, 1, muted, back)

def draw_chart_day(hours, now_hour, sky, page=0, pages=3, demo=False):
    """Today, hour by hour: 24 bars, the current hour's value labelled."""
    mean = _mean(hours)
    back, muted = _chart_frame("Today", "" if mean is None else "average %d" % round(mean), sky, page, pages, demo)
    _axes(back, muted)
    slot = (PLOT_R - PLOT_L) / 24
    for h in range(24):
        x = int(PLOT_L + h * slot + 1.5)
        v = hours[h]
        if v is None:
            G.fillRect(x + 3, PLOT_B - 2, 3, 2, blend(INK, back, 0.25))      # an hour with no reading
        else:
            _bar(x, 9, v)
    for h, text in ((0, "12am"), (6, "6am"), (12, "noon"), (18, "6pm")):
        label(int(PLOT_L + h * slot), PLOT_B + 6, text, 1, muted, back)
    latest = [h for h in range(24) if hours[h] is not None]
    if not latest:
        G.setTextColor(muted, back)
        _nothing(back, muted, "No readings yet today")
    else:
        h = latest[-1]                                                         # label only the newest bar
        x = int(PLOT_L + h * slot + 1.5)
        top = PLOT_B - int((PLOT_B - PLOT_T) * hours[h] / 100)
        G.setTextColor(INK, back)
        text = "%d" % round(hours[h])
        if _font(1) is not None:
            G.drawCenterString(text, min(max(x + 4, PLOT_L + 10), PLOT_R - 10), max(PLOT_T - 16, top - 17), _font(1))
    flush()

def draw_chart_week(days, sky, page=1, pages=3, demo=False):
    """The last seven days: a bar a day, each labelled with its average."""
    mean = _mean([d[2] for d in days])
    back, muted = _chart_frame("This week", "" if mean is None else "average %d" % round(mean), sky, page, pages, demo)
    _axes(back, muted)
    slot = (PLOT_R - PLOT_L) / 7
    for i, (wd, dom, v) in enumerate(days):
        x = int(PLOT_L + i * slot + (slot - 26) / 2)
        today = i == len(days) - 1
        G.setTextColor(INK if today else muted, back)
        if _font(1) is not None:
            G.drawCenterString(WEEKDAYS[wd], x + 13, PLOT_B + 6, _font(1))
        if v is None:
            G.fillRect(x + 8, PLOT_B - 2, 10, 2, blend(INK, back, 0.25))
            continue
        _bar(x, 26, v)
        top = PLOT_B - int((PLOT_B - PLOT_T) * v / 100)
        G.setTextColor(INK, back)
        if _font(1) is not None:
            G.drawCenterString("%d" % round(v), x + 13, max(PLOT_T - 16, top - 17), _font(1))
    if mean is None:
        G.setTextColor(muted, back)
        _nothing(back, muted, "No readings this week yet")
    flush()

def draw_chart_month(year, month, first_wd, ndays, today, avgs, sky, page=2, pages=3, demo=False):
    """This month as a calendar: each day a tile coloured by its average, with a key."""
    back, muted = _chart_frame("%s %d" % (MONTHS[month - 1], year), "", sky, page, pages, demo)
    cw, ch, x0, y0 = 42, 24, 14, 54
    for i, name in enumerate(("M", "T", "W", "T", "F", "S", "S")):
        G.setTextColor(muted, back)
        if _font(1) is not None:
            G.drawCenterString(name, x0 + i * cw + cw // 2 - 2, 34, _font(1))
    rows = (first_wd + ndays + 6) // 7
    if rows > 5:
        ch = 22                                                 # a six-row month: slimmer tiles
    for d in range(1, ndays + 1):
        cell = first_wd + d - 1
        x, y = x0 + (cell % 7) * cw, y0 + (cell // 7) * ch
        v = avgs.get(d)
        if v is None:
            fill, ink = blend(INK, back, 0.07), muted
        else:
            fill, ink = chart_colour(v), WHITE
        if d == today:                                          # today wears a ring
            G.fillRoundRect(x - 1, y - 1, cw - 2, ch - 2, 6, INK)
        G.fillRoundRect(x + 1, y + 1, cw - 6, ch - 6, 4, fill)
        G.setTextColor(ink, fill)
        if _font(1) is not None:
            G.drawCenterString(str(d), x + cw // 2 - 2, y + (2 if ch > 22 else 1), _font(1))
    ky = 205                                                    # the key: colour is never the only cue
    kx = 30
    for floor, colour in reversed(CHART_BANDS):
        G.fillRoundRect(kx, ky + 2, 12, 12, 3, colour)
        text = "%d+" % floor if floor else "0+"
        label(kx + 16, ky, text, 1, muted, back)
        kx += 54
    flush()

# ---- pairing / setup screens ----
# Plain black-on-white modules, nothing styled: the watch team learned the hard way
# that a prettier QR is one some phones refuse (airtrack-watch, PairingQr.mc).
QR_X, QR_Y, QR_W = 12, 20, 200

def draw_pairing(link, note=""):
    bg = SKY["happy"]
    G.fillScreen(bg)
    G.drawQR(link, QR_X, QR_Y, QR_W)
    label(224, 40, "Adopt", 3, DARK, bg)
    label(224, 70, "me!", 3, DARK, bg)
    heart(250, 122, RED)
    label(224, 150, "Scan with", 1, DARK, bg)
    label(224, 166, "the AirTrack", 1, DARK, bg)
    label(224, 182, "app", 1, DARK, bg)
    if note:
        label(8, 222, note, 1, INK, bg)
    flush()

def draw_setup(phase="form", setup_qr="", ap_name="AirPet", url="192.168.4.1", why="", can_cancel=False, next_url=None, by_app=False,
               easy_url="http://airtrack"):
    """Setup mode. The QR is the AirTrack app's setup deep link: scanned with the phone's
    camera, the app joins its network and does the rest. Without the app: join the open
    network, open its page. Then the steps after each answer, and the result.
    phase: form | joining | wifi_ok | redeeming | done | failed | kick."""
    bg = SKY["happy"]
    G.fillScreen(bg)
    if phase == "form":
        label(14, 10, "Let's get set up", 3, DARK, bg)
        # the text column stops short of the QR (x 176 on); the no-app line goes under it.
        # The QR carries the networks it can see, so it's dense: as big as the row allows.
        for i, line in enumerate(("Scan me with", "your phone", "camera: the", "AirTrack app", "does the rest.")):
            label(14, 46 + i * 18, line, 1, DARK, bg)
        try:
            G.drawQR(setup_qr, 176, 40, 134)
        except Exception as e:
            print("faces: no QR:", e)
            G.fillRect(176, 40, 134, 134, WHITE)
        # about 40 characters fit across at this size, 21 beside the QR
        # the other way in, which still needs the app: only it issues pairing codes
        label(14, 144, "Or join my Wi-Fi", 1, blend(DARK, bg, 0.7), bg)
        label(14, 162, "\"%s\"," % ap_name, 1, blend(DARK, bg, 0.7), bg)
        label(14, 180, "open %s and enter a" % easy_url, 1, blend(DARK, bg, 0.7), bg)
        label(14, 196, "pairing code from the AirTrack app.", 1, blend(DARK, bg, 0.7), bg)
        label(14, 216, "Stuck? Tap me. Hold me to go back." if can_cancel else "Stuck? Tap me.", 1, blend(DARK, bg, 0.6), bg)
    else:
        title = {"joining": "Joining the Wi-Fi...", "wifi_ok": "Wi-Fi joined!", "redeeming": "Pairing...",
                 "done": "Paired! Hello!", "failed": "Hmm, that didn't work", "kick": "Bringing my page back..."}.get(phase, "")
        label(14, 20 if phase == "wifi_ok" else 60, title, 3, DARK, bg)
        if phase == "done" and by_app:
            label(14, 110, "Your phone will let go of me", 1, DARK, bg)
            label(14, 128, "in a moment.", 1, DARK, bg)
        elif phase == "wifi_ok":
            # it's on the home Wi-Fi now, and so is the phone: carry on at its address there
            where = (next_url or "").replace("http://", "").rstrip("/")
            label(14, 62, "I've closed my own Wi-Fi, so", 1, DARK, bg)
            label(14, 80, "your phone goes back to yours.", 1, DARK, bg)
            label(14, 98, "Then scan me, or go to", 1, DARK, bg)
            label(14, 116, where or url, 1, INK, bg)
            if next_url:
                try:
                    G.drawQR(next_url, 196, 96, 110)
                except Exception as e:
                    print("faces: no QR:", e)
            label(14, 150, "The pairing code comes from", 1, blend(DARK, bg, 0.7), bg)
            label(14, 168, "the AirTrack app: Settings,", 1, blend(DARK, bg, 0.7), bg)
            label(14, 186, "Connections, Pair a device.", 1, blend(DARK, bg, 0.7), bg)
        elif phase == "failed":
            for i, line in enumerate(_wrap(why, 40)[:3]):
                label(14, 110 + i * 20, line, 1, DARK, bg)
            label(14, 180, "Have another go on the phone.", 1, DARK, bg)
        elif phase == "done":
            label(14, 110, "Give me a moment to get ready.", 1, DARK, bg)
        elif phase == "redeeming" and by_app:
            label(14, 110, "Checking the code with AirTrack.", 1, DARK, bg)
    flush()

def _wrap(text, width):
    lines, line = [], ""
    for word in text.split(" "):
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = (line + " " + word).strip()
    if line:
        lines.append(line)
    return lines
