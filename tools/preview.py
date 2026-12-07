# Draw the device's screens WITHOUT the device, to look at them.
#
# Runs the real faces.py under MicroPython against the test stub, which records every
# drawing call, then replays the calls as SVG. Shapes and layout are exact; text is set
# in the same typeface but its metrics are approximate, and sprites show as outlines.
# Run with `just preview` (container), which also turns the SVGs into PNGs.
import sys, os, time
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import M5

state = {"font": "Montserrat14", "fg": 0, "bg": None}
def size_of(font):
    try:
        return int("".join(ch for ch in str(font) if ch.isdigit()))
    except ValueError:
        return 14

def setFont(self, font):
    state["font"] = font
    M5._Lcd.calls.append(("setFont", font))
def textWidth(self, text):
    return int(len(text) * size_of(state["font"]) * 0.52)   # measured against the device: ~7.3 px a character at 14
M5._Lcd.setFont = setFont
M5._Lcd.textWidth = textWidth

import faces, history

def hexc(c):
    return "#%06x" % (c & 0xFFFFFF)

def svg(calls, size=(320, 240)):
    w, h = size
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" font-family="Montserrat, sans-serif" font-weight="500">' % (w, h, w * 2, h * 2)]
    fg = 0
    for c in calls:
        n = c[0]
        if n == "fillScreen":
            out.append('<rect width="%d" height="%d" fill="%s"/>' % (w, h, hexc(c[1])))
        elif n == "fillRect":
            out.append('<rect x="%d" y="%d" width="%d" height="%d" fill="%s"/>' % (c[1], c[2], c[3], c[4], hexc(c[5])))
        elif n == "fillRoundRect":
            out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="%d" fill="%s"/>' % (c[1], c[2], c[3], c[4], c[5], hexc(c[6])))
        elif n == "fillCircle":
            out.append('<circle cx="%d" cy="%d" r="%d" fill="%s"/>' % (c[1], c[2], c[3], hexc(c[4])))
        elif n == "fillEllipse":
            out.append('<ellipse cx="%d" cy="%d" rx="%d" ry="%d" fill="%s"/>' % (c[1], c[2], c[3], c[4], hexc(c[5])))
        elif n == "fillTriangle":
            out.append('<polygon points="%d,%d %d,%d %d,%d" fill="%s"/>' % (c[1], c[2], c[3], c[4], c[5], c[6], hexc(c[7])))
        elif n == "drawLine":
            out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s"/>' % (c[1], c[2], c[3], c[4], hexc(c[5])))
        elif n == "setTextColor":
            fg = c[1]
        elif n in ("drawString", "drawRightString", "drawCenterString"):
            size = size_of(c[4]) if len(c) > 4 else 14
            anchor = {"drawString": "start", "drawRightString": "end", "drawCenterString": "middle"}[n]
            text = str(c[1]).replace("&", "&amp;").replace("<", "&lt;")
            out.append('<text x="%d" y="%d" font-size="%d" text-anchor="%s" fill="%s">%s</text>' % (c[2], c[3] + int(size * 0.92), size, anchor, hexc(fg), text))
        elif n == "drawPng":
            out.append('<rect x="%d" y="%d" width="60" height="60" fill="none" stroke="#888" stroke-dasharray="4"/>' % (c[2], c[3]))
    out.append("</svg>")
    return "\n".join(out)

def shot(name, draw):
    M5._Lcd.calls = []
    draw()
    with open("/w/preview/%s.svg" % name, "w") as f:
        f.write(svg(M5._Lcd.calls, faces._clock_size if faces._clock is not None else (320, 240)))
    print("drew", name)

try:
    os.mkdir("/w/preview")
except OSError:
    pass
faces.begin()
faces.SPRITES = "/nowhere"          # shapes fallback: the charts and overlays are what we're checking

# a month of plausible history ending "now": cleaner at night, a dip at each rush hour
now = time.mktime((2026, 10, 14, 15, 20, 0, 0, 0))
h = history.History("/tmp/preview_history.json"); h.hours = {}; h.days = {}
seed = 7
for back in range(13 * 24 + 15, -1, -1):
    t = now - back * 3600
    hour = history.local(t)[3]
    seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
    day_mood = ((t // 86400) * 37 % 23) - 9
    v = 74 + day_mood - (16 if hour in (8, 9, 17, 18) else 0) - (7 if 10 <= hour <= 16 else 0) + (seed % 13) - 6
    h.add(max(4, min(98, v)), t, save=False)
sky = faces.SKY["happy"]
hours, hour_now = h.day(now)
shot("chart_day", lambda: faces.draw_chart_day(hours, hour_now, sky))
shot("chart_week", lambda: faces.draw_chart_week(h.week(now), sky))
y, m, fw, nd, today, avgs = h.month(now)
shot("chart_month", lambda: faces.draw_chart_month(y, m, fw, nd, today, avgs, sky))
shot("chart_day_empty", lambda: faces.draw_chart_day([None] * 24, 9, sky, demo=True))
ORDER = ("pebble", "stick", "leaf", "acorn", "daisy", "feather", "pinecone", "conker", "butterfly", "clover", "shell", "ladybird")
shot("walk_ready", lambda: faces.draw_face("happy", "base", readout=71, battery=(62, False), sniff="ready", charts=True, walk="ready", note="Dummy", sound=True))
shot("walk_trot", lambda: faces.draw_face("happy", "trot_0", readout=71, battery=(62, False), sniff="ready", charts=True, walk=2))
shot("walk_found", lambda: faces.draw_face("happy", "joy", readout=71, battery=(62, False), walk=3, speech="A four-leaf clover!", badge=("clover", 2)))
shot("walk_tour", lambda: faces.draw_face("happy", "base", readout=71, battery=(62, False), walk=0, callout=("When we get somewhere new, I might find a treasure. Fresh air has the best ones!", None, True)))
shot("walk_tour_part", lambda: faces.draw_face("happy", "base", readout=71, battery=(62, False), walk=0, callout=("Walkies! While you walk, I trot along and sniff the air every few minutes.", 5, True)))
import facts
shot("book", lambda: faces.draw_book([(k, facts.TITLES[k]) for k in facts.ORDER], ["particles", "changing", "lungs", "coughs", "stronger", "kerb", "legs"]))
shot("fact", lambda: faces.draw_face("happy", "base", readout=71, battery=(62, False), walk="ready", callout=(facts.PAGES["quiet"][0], None, True)))
ring = [82, 76, 60, 52, 48, 55, 68, 74, 80, 85, 85, 88]
faces.clock_begin(0)
shot("clock", lambda: faces.draw_clock(7, 45, ring, "happy", date_text="Tue 6 Oct", place="Richmond, London", readout=71))
shot("clock_morning", lambda: faces.draw_clock(7, 2, ring, "happy", date_text="Tue 6 Oct", place="Richmond, London", readout=71, speech="Fresh now, stuffy later. Park later?"))
shot("clock_night", lambda: faces.draw_clock(22, 30, [80] * 12, "happy", "closed", date_text="Tue 6 Oct", place="Richmond, London", readout=84, night=True))
faces.clock_end()
faces.clock_begin(1)
shot("clock_portrait", lambda: faces.draw_clock(7, 45, ring, "happy", date_text="Tue 6 Oct", place="Richmond, London", readout=71))
faces.clock_end()
shot("walk_done", lambda: faces.draw_walk_done(14, 620, 76, [("stick", 1), ("acorn", 1), ("daisy", 2)], "happy"))
shot("walk_done_nothing", lambda: faces.draw_walk_done(1, 12, None, [], "sleepy"))
shot("shelf", lambda: faces.draw_shelf(ORDER, {"pebble": 9, "stick": 4, "leaf": 6, "acorn": 2, "daisy": 3, "feather": 1, "conker": 1}, ("daisy",)))
shot("sniff_ready", lambda: faces.draw_face("happy", "base", readout=84, battery=(62, False), sniff="ready", charts=True, muted=True))
shot("sniff_busy", lambda: faces.draw_face("happy", "sniff", readout=84, battery=(62, False), sniff="busy"))
shot("sniff_resting", lambda: faces.draw_face("happy", "base", readout=84, battery=(62, False), sniff="ready", note="Wi-Fi isn't answering"))
shot("sniff_verdict", lambda: faces.draw_face("happy", "joy", readout=88, battery=(62, False), sniff="ready", speech="Ooh, lovely fresh air!"))
shot("sniff_verdict_bad", lambda: faces.draw_face("panting", "closed", readout=14, battery=(62, False), sniff="ready", speech="Cough! Let's find a park."))
shot("face_battery", lambda: faces.draw_face("happy", "base", readout=84, battery=(62, False), muted=True))
shot("face_battery_low_usb", lambda: faces.draw_face("panting", "base", readout=31, note="Sniffing the breeze...", battery=(14, True)))
shot("status", lambda: faces.draw_status("AirPet", [("Battery", "100%, 4.14 V, on USB"), ("Wi-Fi", "HomeWiFi, signal -76 dBm"), ("Address", "192.168.1.23"), ("Air quality", "84, checked just now"), ("Next check", "in 10 min"), ("Mood", "Thriving"), ("Location", "from 10 Wi-Fi networks"), ("Credits", "980 of 1000 left"), ("Last problem", "none"), ("Software", "41a9a76, 2026-10-04"), ("Token", "aapk_dev_...a1b2"), ("Running", "1 h 7 min, clock set")], sky, tips=True))
shot("setup", lambda: faces.draw_setup("form", "airtrack://setup/AirPet?h=1&n=Home,Next%20door,Sam%E2%80%99s%20iPhone", "AirPet", "192.168.4.1", can_cancel=True))
