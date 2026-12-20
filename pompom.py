# pompom.py — AirPet the air Shiba, on the M5Stack CoreS3
# Runs on the UIFlow2 (uiflow-micropython) firmware. Save onto the device as main.py so
# it starts on boot, alongside faces.py, reactions.py, history.py, pulse.py and your
# config.py. This file is the creature's day: config, the main loop, and the wiring
# between what it senses (reactions), what the API says
# (pulse) and what it shows (faces).
#
# Press Sniff and it checks the air right here and says what it finds. Stroke it and
# hearts stream up; pat it (tap) and it wags. The little chart button opens today's
# chart (swipe there for this week and this month); tap three times quickly for the details screen (which has the sound on/off
# button); hold to cycle its moods (a demo override until the next poll). Shake, tilt, or hide its eyes and
# it answers. Set it down and it dozes; lift it and it wakes.

import time

import M5
import machine

import faces
import history
import walk
import facts
import clock
import settings
import setup
import pulse
import reactions
import shared
from shared import (read_accel, deviation, read_battery, software_version, jitter, ago, span,
                    wifi_note, MODEM_NOTES, load_config)
from faces import FACES, mood_for_score

# ---- lift-to-wake tuning ----
# Two thresholds, on purpose. WAKE_THRESH is the jolt needed to wake it from
# sleep — keep it firm so a desk bump doesn't wake it. STILL_THRESH is much
# smaller: while it's awake, any wobble above it (like the micro-tremor of a
# hand holding it) counts as "still being handled" and keeps it awake. Only
# genuine desk-flat stillness falls below it and lets it doze.
WAKE_THRESH  = 0.15     # accel (g) jolt to wake from sleep — a real lift
STILL_THRESH = 0.03     # below this it's judged truly at rest; hand-held jitter stays above
SLEEP_AFTER  = 10.0     # seconds of genuine stillness before AirPet dozes off
BRIGHT       = 200      # screen brightness when awake (0-255)
BRIGHT_DIM   = 40       # the clock on battery after a minute, and the clock at night

# ---- pairing ----
# AirPet pairs as any third party does: a token redeemed with curl and baked
# into config.py. QR pairing is built (pulse.py) but OFF until the server
# makes the QR flow public and scoped; it stays off until then.
QR_PAIRING = False

# ---- polling ----
# The server sends a ttl with every score; we honour it but never go faster than
# POLL_MIN (battery and credits both bill per poll). The exception is a walk: if
# it's been handled since the last poll it's probably somewhere new, so it polls
# again as soon as POLL_MIN allows rather than waiting out the ttl. While unpaired
# the poll is just "has anyone adopted me yet?" — a 401 costs nothing, so it can
# be brisk.
POLL_MIN       = 15 * 60
POLL_IDLE      = 3 * 60 * 60   # sitting still, a check every three hours: walks get the credits
POLL_UNPAIRED  = 20
POLL_RETRY     = 5 * 60
POLL_NO_WIFI   = 60
YAWN_EVERY     = 30 * 60   # at most one doze-off yawn per half hour: gentle and rare
BATTERY_EVERY  = 20        # seconds between battery readings
LAST_PATH      = "/flash/pompom_last.json"   # the last real reading, so it wakes as it was
SEEN_PATH      = "/flash/pompom_seen.json"   # which first-time explanations the child has had
STATUS_FOR     = 45        # the details screen puts itself away after this many seconds
CHART_FOR      = 60        # ... and so do the charts
SNIFF_REST     = 20        # pressed again within this many seconds, it sniffs and gives the SAME
                           # answer without asking the server: each real sniff costs a credit, and
                           # a child presses twice. (No "rest" is shown: kids aren't patient.)
REPLAY_MS      = 1300      # how long that pretend sniff lasts
SPEECH_FOR     = 4         # how long it says what it smelt
# ---- the clock ----
# Stood on an edge it's a clock (clock.py). Which edge needs which quarter-turn of the
# screen is a thing to confirm on the device: if the clock comes up sideways or upside
# down, swap the entries here. (axis, sign of gravity along it) -> quarter-turns clockwise.
EDGE_TURN      = {("y", 1): 0, ("y", -1): 2, ("x", 1): 1, ("x", -1): 3}   # y swapped after the first try, 6 Oct 2026
CLOCK_BLINK_MS = 6000      # it blinks on the clock face about this often
PANEL_FOR      = 60        # the shelf and the walk's summary put themselves away too
FACT_HOLD      = 7         # seconds a finished page of an air fact waits before turning itself
TROT_FRAME_MS  = 120       # the trot's beat, like the sniff's
POCKET_MS      = 3000      # on a walk, covered this long = in a pocket: screen off, walk goes on
JOB_SLICE_MS   = 12        # how long a tick spends advancing a background job
SNIFF_FRAME_MS = 120       # the sniffing animation's beat, start to start. A frame takes ~92 ms to
                           # draw, so this is about as fast as it can go: roughly 7 a second
CHARTS         = 3         # today / this week / this month
PET_FOR        = 1100      # ms it goes on enjoying it after the last stroke
PET_FRAME_MS   = 120       # the petting animation's beat

# ---- sensors (each falls back quietly if the build lacks it) ----
def touch_pos():
    try:
        return (M5.Touch.getX(), M5.Touch.getY())
    except Exception:
        return None

def touching():
    try:
        return M5.Touch.getCount() > 0
    except Exception:
        try:
            return M5.BtnPWR.isPressed()
        except Exception:
            return False

def proximity():
    try:
        return M5.Als.getProximitySensorData()
    except Exception:
        return None

def screen_on(level=None):
    try:
        M5.Lcd.setBrightness(BRIGHT if level is None else level)
    except Exception:
        pass

def screen_off():
    try:
        M5.Lcd.setBrightness(0)
    except Exception:
        M5.Lcd.fillScreen(0x000000)

def status_note(result):
    # A quiet line for the states where the mood can't be trusted. Kind, not alarming.
    if result is None:
        return ""
    if result.status == pulse.OK:
        return ""
    return {
        pulse.FORBIDDEN:   "Needs AirTrack Premium",
        pulse.NO_NETWORK:  "No Wi-Fi - having a nap",
        pulse.THROTTLED:   "Having a little rest",
        pulse.UNAVAILABLE: "Can't sniff the air just now",
        pulse.NO_LOCATION: "Not sure where I am",
        pulse.BAD_PAYLOAD: "That smelled odd - trying again",
    }.get(result.status, "")

# What it says while it's waking up. One at random per boot: the same line every
# time is a loading screen, a different one is a personality.
BOOT_LINES = (
    "Sniffing the breeze...",
    "Fluffing my tail...",
    "Polishing my nose...",
    "Wagging up to speed...",
    "Untangling the fluff...",
    "Asking the trees for news...",
    "Herding the clouds...",
    "Finding my good ear...",
    "Reticulating fluff...",
    "Nose: on. Tail: on.",
    "Is it walkies yet?",
    "Yawning very widely...",
)

def boot_line():
    try:
        import os
        return BOOT_LINES[os.urandom(1)[0] % len(BOOT_LINES)]
    except Exception:
        return BOOT_LINES[0]

def status_rows(link, mood, last, last_ok, next_poll, problem, quota, booted):
    """What the details screen shows. Plain words; nothing here is secret (the token is
    only hinted at) and nothing says where it is, because it doesn't know: AirTrack works
    its location out from the Wi-Fi networks nearby and sends back only a score."""
    now = time.ticks_ms()
    try:
        volts = "%.2f V" % (M5.Power.getBatteryVoltage() / 1000)
    except Exception:
        volts = "? V"
    level, powered = read_battery()
    ssid, rssi, ip = link.wifi_info()
    rows = [("Battery", "%s%%, %s, %s" % ("?" if level is None else level, volts, "on USB" if powered else "on battery"))]
    if link.fake:
        rows.append(("Network", "off: pretend air (FAKE_AIR)"))
    elif link.modem is not None:
        mobile = link.mobile_info()
        if mobile:
            rows.append(("Mobile", "%s %s, signal %s dBm" % (mobile[0] or "?", mobile[1] or "", mobile[3])))
        else:
            rows.append(("Mobile", MODEM_NOTES.get(link.modem.problem, "finding the network...")))
    if link.fake:
        pass
    elif ssid:
        rows.append(("Wi-Fi", "%s, signal %s dBm" % (ssid, rssi)))
        if link.modem is None:
            rows.append(("Address", str(ip)))
    elif link.on_cellular():
        rows.append(("Wi-Fi", "scanning only, to locate"))
    else:
        rows.append(("Wi-Fi", wifi_note(link) or "not connected"))
    if last_ok is None:
        rows.append(("Air quality", "not checked yet"))
    else:
        rows.append(("Air quality", "%d, checked %s" % (last_ok[0], ago(now, last_ok[1]))))
    due = time.ticks_diff(next_poll, now) // 1000
    rows.append(("Next check", "any moment" if due <= 0 else "in " + span(due)))
    rows.append(("Mood", faces.LABELS[mood]))
    if link.fake:
        rows.append(("Location", "nowhere: FAKE_AIR is on"))
    elif link.last_source == "wifi":
        rows.append(("Location", "from %d Wi-Fi networks" % link.last_aps))
    elif link.last_source == "home":
        rows.append(("Location", "home (no Wi-Fi fix)"))
    else:
        rows.append(("Location", "not worked out yet"))
    if link.fake:
        rows.append(("Credits", "none used: pretend air"))
    elif quota is None:
        rows.append(("Credits", "checking..." if link.online() else "need Wi-Fi to check"))
    elif quota is False:
        rows.append(("Credits", "couldn't check"))
    else:
        rows.append(("Credits", "%s of %s left" % (quota.get("remaining", "?"), quota.get("limit", "?"))))
    rows.append(("Last problem", "none" if problem is None else "%s, %s" % (problem[0], ago(now, problem[1]))))
    rows.append(("Software", software_version()))
    rows.append(("Token", link.token_hint()))
    rows.append(("Running", "%s, clock %s" % (span(time.ticks_diff(now, booted) // 1000), "set" if link.clock_set else "not set")))
    return rows

def problem_word(link, result):
    # the terse form, for the details screen's one line
    if not link.online():
        if link.on_cellular() or (link.transport == pulse.CELLULAR and link.modem_missing()):
            return MODEM_NOTES.get(link.modem.problem, "mobile not ready").lower()
        return {pulse.WIFI_NOT_SET: "no Wi-Fi set", pulse.WIFI_NOT_FOUND: "Wi-Fi not found",
                pulse.WIFI_BAD_PASSWORD: "Wi-Fi password wrong"}.get(link.wifi_problem, "Wi-Fi not answering")
    return {pulse.FORBIDDEN: "needs Premium", pulse.THROTTLED: "out of credits",
            pulse.UNAVAILABLE: "service unavailable", pulse.NO_LOCATION: "couldn't locate",
            pulse.BAD_PAYLOAD: "odd reply", pulse.UNPAIRED: "token not accepted",
            pulse.NO_NETWORK: "no reply"}.get(result.status, result.status)

def load_seen():
    """The first-time explanations already shown: {"walk": True, ...}."""
    try:
        import json
        with open(SEEN_PATH) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def save_seen(seen):
    try:
        import json
        with open(SEEN_PATH, "w") as f:
            json.dump(seen, f)
    except OSError as e:
        print("pompom: couldn't save what the child has seen:", e)

def load_last():
    return shared.load_last(LAST_PATH)

def save_last(score):
    shared.save_last(score, LAST_PATH)

def _forecast_for(day, lat, lon):
    # a forecast job that remembers which day it was for
    link = _LINK[0]
    got = yield from link.forecast_job(day, lat, lon)
    return (day, got)

_LINK = [None]

# ---- main ----
def main():
    M5.begin()
    cfg = load_config()
    link = pulse.Pulse(cfg["api_base"], cfg["pair_scheme"], token=cfg["token"],
                       home=cfg["home"], transport=cfg["transport"], apn=cfg["apn"],
                       fake=cfg["fake"])
    _LINK[0] = link
    if link.modem is not None:
        try:
            M5.Power.setExtOutput(True, 0xFF)   # the modem takes its 5 V from the Grove port
        except Exception as e:
            print("pompom: couldn't switch on port power:", e)
    can_poll = link.paired or QR_PAIRING   # no token and no QR: nothing to poll with
    portal = None                         # setup mode (setup.Portal) while it's open
    portal_phase = None

    def draw_setup():
        faces.draw_setup(portal.phase, setup.setup_link(cfg["pair_scheme"], portal.known + portal.ssids), setup.AP_NAME,
                         setup.AP_IP, portal.why, can_cancel=can_poll, next_url=portal.sta_url, by_app=portal.by_app,
                         easy_url=setup.EASY_URL)

    def open_setup():
        nonlocal portal, portal_phase
        known = [n["ssid"] for n in cfg["networks"]]
        try:
            here = link.wifi_info()[0]
            if here and here not in known:
                known.insert(0, here)
        except Exception:
            pass
        portal = setup.Portal(link, [], scanner=link.scan_names, known=known)
        portal.ssids = [] if link.fake else link.scan_names()   # for the QR: what it can see right now
        try:
            with open("/flash/version.txt") as f:
                portal.version = f.read().strip()[:40]
        except OSError:
            pass
        portal.open()
        portal_phase = None
        print("pompom: setup mode: join", setup.AP_NAME, "and open", setup.AP_IP)

    def close_setup():
        nonlocal portal, portal_phase
        if portal is not None:
            portal.close()
        portal, portal_phase = None, None

    # Its mood is simply the air at the last check: the score's band, nothing more. (It
    # used to follow a slow "wellbeing" that lagged the readings; AQ 63 beside a Sleepy dog
    # read as a bug, and a lag is not something you can explain to a seven-year-old.)
    hist = history.History()              # what the air has been, hour by hour and day by day
    senses = reactions.Senses()
    voice = reactions.Voice()
    remembered = None if cfg["fake"] else load_last()
    mood = mood_for_score(remembered) if remembered is not None else "happy"
    idx = FACES.index(mood)

    # Show it straight away, as it last felt: joining Wi-Fi blocks for a few seconds
    # and a blank screen reads as "broken".
    faces.begin()
    faces.draw_face(mood, "base", note=boot_line())
    screen_on()
    if setup.asked_again() or (not can_poll and not QR_PAIRING):
        open_setup()                      # nothing set up, or a failed setup restarted it
    if link.fake:
        print("pompom: FAKE_AIR is on - pretend air, no network")
        if cfg["networks"]:               # ... except to learn the time, for the clock
            link.connect_any(cfg["networks"])
    elif link.transport != pulse.CELLULAR and can_poll and not link.connect_any(cfg["networks"]):
        print("pompom: no Wi-Fi (%s)" % link.wifi_problem)
    # Slow things happen as background jobs, one at a time, a step per tick: getting the
    # modem onto a network (up to a minute), a poll over mobile (seconds), the credit
    # check. It keeps blinking and answering pats meanwhile.
    job, job_kind = None, None
    queue = []                            # (kind, generator) waiting their turn
    poll_ctx = None                       # what the running poll needs to finish: (was_paired, old_link)
    if link.modem is not None:
        queue.append(("modem", link.bring_up_job()))
    last = None                           # last poll Result
    next_poll = time.ticks_ms()           # poll straight away
    last_poll = None                      # ticks of the last poll, for the walk rule
    handled = False                       # picked up since the last poll?
    last_yawn = None                      # ticks of the last doze-off yawn
    next_blink = time.ticks_add(time.ticks_ms(), 3000)
    next_wag = time.ticks_add(time.ticks_ms(), 4000)
    booted = time.ticks_ms()
    battery = read_battery()
    next_battery = time.ticks_add(booted, BATTERY_EVERY * 1000)
    last_ok = None                        # (score, ticks) of the last good reading
    problem = None                        # (what, ticks) of the last thing that went wrong
    asked = False                         # the child pressed Sniff: this poll is theirs, and gets a verdict
    sniff_ready = time.ticks_ms()         # until then, a sniff repeats the last answer
    last_verdict = None                   # (words, pose, clip) of the last sniff, for repeating
    replay_at = None                      # when a repeated sniff gives its answer
    sniff_tick, next_sniff_frame = 0, 0   # the nose-up, nose-down wait
    saying, saying_until = None, 0        # the line it's speaking, and until when
    idle = None                           # an idle animation in progress (a generator), or None
    petting, pet_until = False, 0         # being stroked, and until when it keeps enjoying it
    pet_tick, next_pet_frame = 0, 0
    page = 0                              # 0 = AirPet; 1, 2, 3 = the day, week and month charts
    page_until = 0
    swallow_tap = False                   # the next "tap" belongs to closing the details screen
    status_open = False                   # the details screen is showing
    status_until = 0
    next_status = 0
    quota = None                          # None = not fetched, False = couldn't, else the dict
    shelf = walk.Shelf(save=not link.fake)   # everything it has ever found (pretend finds aren't kept)
    walk_now = None                       # the walk it's on, or None
    walk_own = False                      # the sniff in flight is one it took itself
    found = None                          # the find it's holding up while it speaks
    panel = None                          # "done" (a walk's summary) or "shelf": over everything else
    panel_until = 0
    done = None                           # the last walk's summary, for the "done" panel
    fresh = ()                            # finds to pick out on the shelf: the ones just brought home
    trot_tick, next_trot, trotting = 0, 0, False
    pocket_since, pocketed = None, False  # covered on a walk: when it began, and "screen off, in a pocket"
    seen = load_seen()                    # first-time explanations the child has already had
    # Something it's explaining in its big bubble, a word at a time: the first-walk tips
    # or an air fact. [page, words shown, when the next word is due, the pages, what it
    # is ("walk" = the first-walk tips, None = a fact), when a finished page turns itself].
    tour = None
    book = facts.Book(save=not link.fake)   # the air facts the child has heard
    fact_after = None                     # (score, score before) of the child's sniff: a fact may follow its verdict
    stance = clock.Stance()               # flat, or stood on an edge
    forecast = clock.Forecast()           # the day's air at home, for the clock's ring
    forecast_queued = set()               # local dates with a forecast request in flight
    clock_speech, clock_speech_until = None, 0   # its morning line, and until when
    clock_said = None                     # the local date it last said it
    clock_minute = None                   # the minute last drawn
    next_clock_blink = 0
    clock_stood = 0                       # ticks when it was stood up: battery dimming counts from here
    clock_dim = False

    def sniff_state():
        return "busy" if asked else "ready"

    def draw(pose="base", hearts=None, speech=None, badge=None):
        # AirPet as it is now, in whatever pose a reaction asks for
        readout = last.score if last is not None and last.status == pulse.OK else None
        if badge is None and found:
            badge = (found, 2)            # still holding up what it found
        walk_ui = None
        if can_poll:                      # a walk is made of sniffs: no token, no walks
            walk_ui = "ready" if walk_now is None else len(walk_now.finds)
        faces.draw_face(mood, pose, hearts, readout=readout,
                        note=("Dummy" if link.fake else wifi_note(link) or status_note(last)),
                        muted=voice.muted, sound=True,
                        battery=battery, sniff=sniff_state() if can_poll else None,
                        speech=speech or saying, charts=True, walk=walk_ui, badge=badge,
                        callout=(tour[3][tour[0]], tour[1], tour[0] < len(tour[3]) - 1) if tour else None)

    def explain(pages, what=None):
        nonlocal tour
        tour = [0, 0, time.ticks_ms(), pages, what, None]

    def explain_on():
        # a tap, or a fact's page timing out: the rest of the page, then the next, then done
        nonlocal tour
        words = len(tour[3][tour[0]].split(" "))
        if tour[1] < words:
            tour[1] = words
            if tour[4] is None:
                tour[5] = time.ticks_add(time.ticks_ms(), FACT_HOLD * 1000)
        elif tour[0] < len(tour[3]) - 1:
            tour = [tour[0] + 1, 0, time.ticks_ms(), tour[3], tour[4], None]
        else:
            if tour[4] == "walk":
                seen["walk"] = True
                save_seen(seen)
            tour = None

    def local_time():
        # (today as a number, (month, hour)) in UK time, or (None, None) before the clock is set
        t = time.time()
        if not history.clock_ok(t):
            return None, None
        y, m, d, hour = history.local(t)[:4]
        return history.key(y, m, d), (m, hour)

    def end_walk():
        # home again: what the walk came to, then its shelf with the new finds picked out
        nonlocal walk_now, found, trotting, pocketed, pocket_since, panel, panel_until, done, fresh
        done = walk_now.summary(time.ticks_ms(), time.ticks_diff)
        fresh = tuple(key for key, _ in done[3])
        walk_now, found, trotting, pocketed, pocket_since = None, None, False, False, None
        link.drop_phone()                 # let the phone switch its hotspot off
        panel, panel_until = "done", time.ticks_add(time.ticks_ms(), PANEL_FOR * 1000)
        voice.say("bark", voice.CHIRP)
        if awake:
            show()

    def on_her_now():
        return awake and not status_open and not page and not panel and link.paired

    def show_status():
        faces.draw_status("AirPet", status_rows(link, mood, last, last_ok, next_poll,
                                                 problem, quota, booted), faces.SKY[mood],
                          muted=voice.muted, tips=bool(seen))

    def show_chart():
        sky = faces.SKY[mood]
        if page == 1:
            hours, hour_now = hist.day()
            faces.draw_chart_day(hours, hour_now, sky, 0, CHARTS, hist.demo)
        elif page == 2:
            faces.draw_chart_week(hist.week(), sky, 1, CHARTS, hist.demo)
        else:
            y, m, first_wd, ndays, today, avgs = hist.month()
            faces.draw_chart_month(y, m, first_wd, ndays, today, avgs, sky, 2, CHARTS, hist.demo)

    def show_clock(pose="base"):
        day, when = local_time()
        hour, minute, date_text = None, 0, ""
        if when is not None:
            t = time.time()
            y, m, d, hour, wd = history.local(t)[:5]
            minute = time.localtime(t + history.uk_offset(t))[4]
            date_text = "%s %d %s" % (faces.WEEKDAYS[wd], d, faces.MONTHS[m - 1][:3])
        ring = forecast.ring(time.time()) if when is not None else [None] * 12
        night = when is not None and clock.is_night(hour)
        if forecast.place:
            place = forecast.place
        elif link.fake or cfg["home"]:
            place = "Sniffing out the day..." if can_poll and when is not None else ""
        else:
            place = "Set HOME in config.py"
        readout = last.score if last is not None and last.status == pulse.OK else None
        faces.draw_clock(hour, minute, ring, mood, "closed" if night else pose, date_text=date_text,
                         place=place, readout=readout, night=night, speech=clock_speech)

    def show():
        if panel == "clock":
            show_clock()
        elif panel == "done":
            faces.draw_walk_done(done[0], done[1], done[2], done[3], mood)
        elif panel == "shelf":
            faces.draw_shelf(walk.ORDER, shelf.counts, fresh)
        elif panel == "book":
            faces.draw_book([(k, facts.TITLES[k]) for k in facts.ORDER], book.heard)
        elif status_open:
            show_status()
        elif page and link.paired:
            show_chart()
        elif link.paired:
            draw()
        elif QR_PAIRING:
            faces.draw_pairing(link.pair_link(), status_note(last))
        elif portal is not None:
            draw_setup()
        else:
            faces.draw_setup("form", setup.setup_link(cfg["pair_scheme"]), setup.AP_NAME, setup.AP_IP)

    show()
    screen_on()
    awake = True
    last_move = time.ticks_ms()
    while True:
        M5.update()
        now = time.ticks_ms()
        accel = read_accel()
        touch = touching()

        # -- setup mode: its own network and the page, until it's all filled in --
        if portal is not None:
            going = portal.tick(now)
            if portal.restart:
                setup.ask_again()         # a failed setup that joined a network: a restart frees the sockets (see setup.Portal._restart)
                machine.reset()
            if portal.phase != portal_phase:
                portal_phase = portal.phase
                draw_setup()
                screen_on()
                if portal.phase == "wifi_ok" and portal.wifi:
                    # the Wi-Fi is worth keeping even if the pairing is abandoned
                    kept = settings.load()
                    settings.save({"networks": portal.wifi["networks"], "token": kept["token"],
                                   "api_base": portal.wifi["api_base"], "pair_scheme": portal.wifi["pair_scheme"], "home": kept["home"]})
                    cfg["networks"] = settings.merge_networks(portal.wifi["networks"], cfg["networks"])
                    for n in portal.wifi["networks"]:
                        if n["ssid"] not in portal.known:
                            portal.known.append(n["ssid"])
            for ev in senses.update(touch, accel, None, now, touch_pos() if touch else None):
                if ev == "hold" and can_poll:
                    close_setup()         # it was set up already: back to itself
                    show()
                    break
                if ev == "tapped" and portal.phase in ("form", "wifi_ok"):
                    # the phone's sign-in sheet only comes back when the phone rejoins:
                    # restart its network so it does
                    faces.draw_setup("kick", setup.setup_link(cfg["pair_scheme"]), setup.AP_NAME, setup.AP_IP, "", can_cancel=can_poll)
                    portal.kick()
                    portal_phase = None   # redraw the step we're on
            if portal is not None and not going and time.ticks_diff(now, portal.finished_at) >= 2500:
                # paired: keep what the page said, and be itself
                kept = portal.result
                had = settings.load()
                settings.save({"networks": kept["networks"], "token": kept["token"],
                               "api_base": kept["api_base"], "pair_scheme": kept["pair_scheme"], "home": had["home"]})
                cfg["networks"] = settings.merge_networks(kept["networks"], cfg["networks"])
                link.token = kept["token"]
                can_poll = True
                close_setup()
                next_poll = now
                show()
            elif portal is not None and portal.phase == "failed" and portal.finished_at is not None and time.ticks_diff(now, portal.finished_at) >= 20000:
                portal.retry()            # the page went back to the form by itself; so does the screen
            time.sleep_ms(20)
            continue

        # -- stood on an edge, it's a clock; laid flat, itself again --
        if stance.update(accel, now, time.ticks_diff) and link.paired:
            if stance.upright and panel != "clock" and walk_now is None and not status_open:
                page, panel, petting, idle = 0, "clock", False, None
                clock_minute, clock_stood, clock_dim = None, now, False
                faces.clock_begin(EDGE_TURN.get(stance.edge, 0))
                if not awake:
                    awake = True
                    screen_on()
                show()
            elif stance.upright and panel == "clock":
                faces.clock_end()                      # turned straight from one edge to another
                faces.clock_begin(EDGE_TURN.get(stance.edge, 0))
                clock_minute = None
                if awake:
                    show()
            elif not stance.upright and panel == "clock":
                panel = None
                faces.clock_end()
                clock_speech = None
                if awake:
                    screen_on()
                    show()

        # -- the seconds loop: it answers being handled --
        for ev in senses.update(touch, accel, proximity() if awake or pocketed else None, now,
                                touch_pos() if touch else None):
            handled = True
            if pocketed:
                # in a pocket on a walk: the jolts of walking mustn't wake the screen.
                # Coming out of the pocket does, and so does a deliberate tap.
                if ev not in ("uncover", "tapped"):
                    continue
                pocketed = False
            if not awake:
                awake = True
                show()
                screen_on()
            last_move = now
            if status_open:
                # the details screen: its button brings the tips back; a touch anywhere
                # else puts the screen away; it ignores being jostled
                if ev == "tapped" and faces.in_setup_button(senses.tap_pos):
                    status_open = False
                    swallow_tap = True
                    open_setup()          # add the phone's hotspot, or pair afresh
                    continue
                if ev == "tapped" and faces.in_tips_button(senses.tap_pos):
                    if seen:                      # show the first-time explanations again
                        seen = {}
                        save_seen(seen)
                        voice.say("chirp")
                    swallow_tap = True
                    status_until = time.ticks_add(now, STATUS_FOR * 1000)
                    show()
                elif ev in ("tapped", "hold"):
                    status_open = False
                    swallow_tap = ev == "tapped"   # that touch was "close", not a pat
                    show()
                continue
            if tour:
                # it's explaining: a tap shows the rest of the page, then turns it, then
                # (after the last) lets them get on. Nothing else interrupts.
                if ev in ("tapped", "hold"):
                    explain_on()
                    swallow_tap = ev == "tapped"
                    show()
                continue
            if panel == "clock":
                # the clock: a tap asks it about the day; a touch or a nudge of any kind
                # brings the brightness back for another minute; the rest is nothing
                clock_stood = now
                if ev == "tapped":
                    swallow_tap = True
                    ring = forecast.ring(time.time())
                    clock_speech = clock.morning_line(*clock.summary(ring))
                    clock_speech_until = time.ticks_add(now, 8000)
                    voice.say("chirp", voice.CHIRP)
                    show()
                continue
            if panel:
                # the walk's summary, then its shelf: a tap moves on, and it ignores the rest
                if ev in ("tapped", "hold"):
                    swallow_tap = ev == "tapped"
                    row = faces.book_row_at(senses.tap_pos, len(facts.ORDER)) if panel == "book" and ev == "tapped" else None
                    if panel == "done":
                        panel, panel_until = "shelf", time.ticks_add(now, PANEL_FOR * 1000)
                    elif row is not None:
                        if facts.ORDER[row] in book.heard:      # hear that one again
                            panel = None
                            explain(facts.PAGES[facts.ORDER[row]])
                        else:
                            panel_until = time.ticks_add(now, PANEL_FOR * 1000)
                            continue                             # not heard yet: nothing to open
                    elif panel == "shelf" and ev == "tapped" and faces.shelf_cell_at(senses.tap_pos, len(walk.ORDER)) is not None:
                        # a find, tapped: it pops out with sparkles; one not found yet shivers
                        key = walk.ORDER[faces.shelf_cell_at(senses.tap_pos, len(walk.ORDER))]
                        if shelf.counts.get(key):
                            voice.say("jingle", voice.CHIRP)
                        else:
                            voice.play(voice.HUM)
                        for frame in range(len(faces.POP)):
                            faces.draw_shelf(walk.ORDER, shelf.counts, fresh, pop=(key, frame))
                        panel_until = time.ticks_add(time.ticks_ms(), PANEL_FOR * 1000)
                        show()
                        continue
                    elif not faces.in_panel_close(senses.tap_pos):
                        panel_until = time.ticks_add(now, PANEL_FOR * 1000)
                        continue                                 # the book and the shelf shut by their X, not by a stray touch
                    else:
                        panel, fresh = None, ()
                    show()
                continue
            if page:
                # the charts: swipe between today, this week and this month; a tap goes
                # back to its face. It ignores shakes, tilts and strokes while they're up.
                if ev in ("swipe_left", "swipe_right"):
                    page = 1 + (page - 1 + (1 if ev == "swipe_left" else -1)) % CHARTS
                    page_until = time.ticks_add(now, CHART_FOR * 1000)
                    show()
                elif ev in ("tapped", "hold"):
                    page = 0
                    swallow_tap = ev == "tapped"
                    show()
                continue
            if ev == "tapped" and link.paired and faces.in_sound_button(senses.tap_pos):
                # the sound button on the top line: sound off, sound on
                swallow_tap = True
                petting = False
                if not voice.toggle_mute():
                    voice.say("chirp")            # a little pop to say it can be heard again
                show()
                continue
            if ev == "tapped" and can_poll and link.paired and faces.in_walk_button(senses.tap_pos):
                # the paw button: off for a walk. During one it's a house: home again.
                swallow_tap = True
                petting = False
                if walk_now is None:
                    walk_now = walk.Walk(now, link.last_place)
                    saying, found, trot_tick = None, None, 0
                    reactions.walkies(draw, mood, voice)
                    if not seen.get("walk"):
                        explain(walk.TOUR, "walk")       # the child's first walk: it explains
                else:
                    end_walk()
                continue
            if (ev == "tapped" and can_poll and link.paired and walk_now is None
                    and faces.in_shelf_button(senses.tap_pos)):
                panel, fresh = "shelf", ()             # the shelf button: everything it's found
                panel_until = time.ticks_add(now, PANEL_FOR * 1000)
                swallow_tap = True
                petting = False
                show()
                continue
            if (ev == "tapped" and can_poll and link.paired and walk_now is None
                    and faces.in_book_button(senses.tap_pos)):
                panel = "book"                         # the book button: the air facts the child has heard
                panel_until = time.ticks_add(now, PANEL_FOR * 1000)
                swallow_tap = True
                petting = False
                show()
                continue
            if ev == "tapped" and link.paired and walk_now is None and faces.in_chart_button(senses.tap_pos):
                page = 1                               # the chart button: open today's chart
                page_until = time.ticks_add(now, CHART_FOR * 1000)
                swallow_tap = True
                petting = False
                show()
                continue
            if ev == "stroke" and link.paired and not asked and not saying:
                # petting: a finger moving across it. Hearts for as long as it goes on.
                if not petting:
                    petting, pet_tick = True, 0
                    next_pet_frame = now
                    reactions.pet_sound(mood, voice)
                pet_until = time.ticks_add(now, PET_FOR)
                continue
            if ev in ("swipe_left", "swipe_right", "stroke"):
                continue                               # on it, a swipe is just a stroke
            if ev == "tapped" and can_poll and link.paired and faces.in_sniff_button(senses.tap_pos):
                # the Sniff button: check the air right here, right now
                swallow_tap = True
                if asked:
                    pass                               # already sniffing
                elif time.ticks_diff(sniff_ready, now) > 0 and last_verdict is not None:
                    # asked again straight away: the air hasn't changed, so it sniffs and
                    # gives the same answer, and no credit is spent
                    asked, replay_at = True, time.ticks_add(now, REPLAY_MS)
                    saying, found = None, None
                    reactions.sniff(draw, voice)
                    sniff_tick = 0
                    next_sniff_frame = time.ticks_add(time.ticks_ms(), SNIFF_FRAME_MS)
                else:
                    asked, walk_own = True, False
                    saying, found = None, None
                    next_poll = now                    # due this very tick
                continue
            if ev == "tapped":
                if link.paired:
                    reactions.pat_sound(mood, voice)   # it answers the moment the finger lifts
                continue
            if ev == "tap" and swallow_tap:
                swallow_tap = False
                continue
            if ev == "triple":
                swallow_tap = False
                # three quick taps: the details screen. Shown at once, then the credit
                # balance is fetched (a free call) and filled in.
                status_open = True
                status_until = time.ticks_add(now, STATUS_FOR * 1000)
                quota = None
                show()
                if not link.fake:
                    queue.append(("quota", link.quota_job()))   # filled in when it arrives
                next_status = time.ticks_add(time.ticks_ms(), 1000)
                continue
            if ev == "tap" and link.paired:
                reactions.pat(draw, mood, voice, sound=False)   # the yip already played
            elif ev == "hold" and link.paired:
                idx = (idx + 1) % len(FACES)
                mood = FACES[idx]
                show()
            elif walk_now is not None and link.paired:
                # on a walk, being swung about is just walking: no shake-out, no rolling
                # eyes. Covered for a while means a pocket (see below), not peekaboo.
                if ev == "cover":
                    pocket_since = now
                elif ev == "uncover":
                    pocket_since = None
            elif ev == "shake" and link.paired:
                reactions.shake(draw, mood, voice)
            elif ev == "tilt_left" and link.paired:
                reactions.look(draw, -1)
            elif ev == "tilt_right" and link.paired:
                reactions.look(draw, 1)
            elif ev == "tilt_none" and link.paired:
                reactions.look_back(draw)
            elif ev == "cover" and link.paired:
                reactions.hide(draw)
            elif ev == "uncover" and link.paired:
                reactions.peekaboo(draw, voice)
            elif not link.paired and ev in ("tap", "hold"):
                show()                    # refresh the QR / setup screen

        # -- the details screen refreshes itself, and closes on its own after a while --
        if status_open:
            if time.ticks_diff(now, status_until) >= 0 or not awake:
                status_open = False
                if awake:
                    show()
            elif time.ticks_diff(now, next_status) >= 0:
                show_status()
                next_status = time.ticks_add(time.ticks_ms(), 1000)

        if panel == "clock":
            day, when = local_time()
            t = time.time()
            # the day's air for the ring: today, and tomorrow from midday, a credit each
            if can_poll and when is not None and (link.fake or cfg["home"]) and not forecast_queued:
                y, m, d = history.local(t)[:3]
                tm = time.localtime(t + history.uk_offset(t) + 86400)
                tomorrow = history.key(tm[0], tm[1], tm[2])
                for want in forecast.wants(t, when[1], day, tomorrow):
                    lat, lon = cfg["home"] if cfg["home"] else (None, None)
                    forecast_queued.add(want)
                    queue.append(("forecast", _forecast_for(want, lat, lon)))
            # once a minute the hands move; now and then it blinks; in the morning it speaks
            minute_now = None if when is None else time.localtime(t + history.uk_offset(t))[4]
            if when is not None and when[1] == clock.MORNING_AT and minute_now < clock.MORNING_FOR // 60 and clock_said != day:
                clock_said = day
                clock_speech = clock.morning_line(*clock.summary(forecast.ring(t)))
                clock_speech_until = time.ticks_add(now, clock.MORNING_FOR * 1000)
                voice.say("chirp", voice.CHIRP)
                clock_minute = None
            if clock_speech and time.ticks_diff(now, clock_speech_until) >= 0:
                clock_speech, clock_minute = None, None
            if awake and minute_now != clock_minute:
                clock_minute = minute_now
                show()
                next_clock_blink = time.ticks_add(now, CLOCK_BLINK_MS + jitter(3000))
            elif awake and time.ticks_diff(now, next_clock_blink) >= 0 and not (when is not None and clock.is_night(when[1])):
                show_clock("blink")
                show_clock()
                next_clock_blink = time.ticks_add(time.ticks_ms(), CLOCK_BLINK_MS + jitter(3000))
            # power: on USB the clock stays lit (dim at night); on battery it dims after a
            # minute, and the doze below switches it off after OFF_AFTER
            if awake:
                night = when is not None and clock.is_night(when[1])
                want_dim = night or (not (battery and battery[1]) and time.ticks_diff(now, clock_stood) >= clock.DIM_AFTER * 1000)
                if want_dim != clock_dim:
                    clock_dim = want_dim
                    screen_on(BRIGHT_DIM if want_dim else None)
        elif panel:
            if not awake:
                panel_until = time.ticks_add(now, PANEL_FOR * 1000)   # it waits for the child to look
            elif time.ticks_diff(now, panel_until) >= 0:
                panel, fresh = None, ()
                show()

        # -- on a walk: count its steps, sniff every few minutes of walking, know when to go home --
        if walk_now is not None:
            walk_now.feel(deviation(accel), now, time.ticks_diff)
            occupied = asked or saying or petting or tour
            if pocket_since is not None and awake and time.ticks_diff(now, pocket_since) >= POCKET_MS:
                pocketed, awake, pocket_since = True, False, None
                screen_off()
            if walk_now.over(now, time.ticks_diff) and not occupied:
                end_walk()
            elif walk_now.sniff_due() and not occupied and time.ticks_diff(sniff_ready, now) <= 0:
                asked, walk_own = True, True      # its own sniff: the same as the child's, unasked
                next_poll = now

        if page and (time.ticks_diff(now, page_until) >= 0 or not awake):
            page = 0                      # the charts put themselves away too
            if awake:
                show()

        if time.ticks_diff(now, next_battery) >= 0:
            fresh = read_battery()
            next_battery = time.ticks_add(now, BATTERY_EVERY * 1000)
            if fresh != battery:
                battery = fresh
                if awake and not status_open and not page and not panel:
                    show()

        # -- a little life while it's being looked at: a blink, and a wag when it's well --
        if tour and time.ticks_diff(now, tour[2]) >= 0 and tour[1] < len(tour[3][tour[0]].split(" ")):
            tour[1] += 1                  # the next word appears
            tour[2] = time.ticks_add(time.ticks_ms(), walk.TOUR_WORD_MS)
            if tour[4] is None and tour[1] >= len(tour[3][tour[0]].split(" ")):
                tour[5] = time.ticks_add(time.ticks_ms(), FACT_HOLD * 1000)   # a fact turns its own pages
            if awake and not status_open and not page and not panel:
                draw()
        elif tour and tour[5] is not None and time.ticks_diff(now, tour[5]) >= 0:
            explain_on()                  # nobody tapped: on it goes, so a fact never holds up a walk
            if awake and not status_open and not page and not panel:
                show()

        quiet = not (status_open or page or panel or tour or asked or saying or petting) and awake and link.paired
        moving = walk_now is not None and walk_now.moving(now, time.ticks_diff)
        if quiet and moving and not senses.busy():
            idle, trotting = None, True   # the child is walking, so it trots
            if time.ticks_diff(now, next_trot) >= 0:
                next_trot = time.ticks_add(time.ticks_ms(), TROT_FRAME_MS)
                reactions.trotting(draw, mood, trot_tick)
                trot_tick += 1
        elif trotting:
            trotting = False              # the child has stopped: it sits
            if quiet:
                draw()
        if idle is not None:
            if not quiet or senses.busy():
                idle = None               # touched, or something else took the screen: drop it
                if quiet:
                    draw()                # ... and stand it back up straight
            else:
                try:
                    next(idle)            # one frame, then back round the loop to look for touches
                except StopIteration:
                    idle = None
        elif quiet and not moving and not senses.busy():
            if time.ticks_diff(now, next_blink) >= 0:
                idle = reactions.blink_frames(draw)
                next_blink = time.ticks_add(time.ticks_ms(), 2800 + jitter(2600))
            elif mood in ("thriving", "happy") and time.ticks_diff(now, next_wag) >= 0:
                idle = reactions.idle_wag_frames(draw)
                next_wag = time.ticks_add(time.ticks_ms(), 5000 + jitter(6000))

        # -- the poll: started when due, finished whenever its answer arrives --
        due = time.ticks_diff(now, next_poll) >= 0
        if not due and handled and last_poll is not None:
            due = time.ticks_diff(now, last_poll) >= POLL_MIN * 1000   # on a walk
        if walk_now is not None:
            due = False                   # on a walk the sniffs are the walk's own (and the child's)
        polling = job_kind == "poll" or any(kind == "poll" for kind, _ in queue)
        if asked and not polling and replay_at is None:
            due = True                    # the child asked: no waiting for the next scheduled poll
        if can_poll and due and not polling:
            on_walk = (handled and last_poll is not None) or asked
            last_poll = now
            handled = False
            poll_ctx = (link.paired, None if link.paired else link.pair_link())
            if walk_now is not None:
                walk_now.began_sniff(walk_own)
            if on_walk and awake and link.paired and not status_open and not page and not panel:
                reactions.sniff(draw, voice)   # it sniffs while the poll finds out
                sniff_tick = 0
                next_sniff_frame = time.ticks_add(time.ticks_ms(), SNIFF_FRAME_MS)
            if not link.online():
                if link.on_cellular():
                    if job_kind != "modem" and not any(kind == "modem" for kind, _ in queue):
                        queue.append(("modem", link.bring_up_job()))
                else:
                    link.connect_any(cfg["networks"])
            if not link.clock_set:
                queue.append(("clock", link.sync_clock_job()))   # so the first reading is filed under the right day
            queue.append(("poll", link.poll_job()))

        # -- background jobs: one at a time, one step a tick --
        if job is None and queue:
            job_kind, job = queue.pop(0)
        if job is not None:
            # Step it for a few milliseconds rather than once: while it's animating, a
            # tick is mostly drawing, and one step a tick would starve a modem exchange.
            finished, value = False, None
            slice_end = time.ticks_add(time.ticks_ms(), JOB_SLICE_MS)
            try:
                while True:
                    next(job)
                    if time.ticks_diff(time.ticks_ms(), slice_end) >= 0:
                        break
                    time.sleep_ms(2)
            except StopIteration as done:
                finished, value = True, done.value
            except Exception as e:           # a job must never take the creature down
                print("pompom: %s job failed:" % job_kind, e)
                finished, value = True, None
            if finished:
                kind, job, job_kind = job_kind, None, None
                if kind == "modem":
                    print("pompom: mobile", link.mobile_info() or link.modem.problem)
                    if not value:
                        problem = (MODEM_NOTES.get(link.modem.problem, "mobile not ready").lower(), time.ticks_ms())
                    if link.modem_missing() and not link.wlan.isconnected():
                        # no modem or no SIM: fall back to Wi-Fi rather than sit offline
                        print("pompom: falling back to Wi-Fi")
                        link.connect_any(cfg["networks"])
                    if awake:
                        show()
                elif kind == "forecast":
                    want, got = value if value else (None, None)
                    forecast_queued.discard(want)
                    if got:
                        forecast.add(got[0], got[1], got[2], day=want, now=time.time())
                        print("pompom: forecast for", want, "at", got[2])
                    else:
                        forecast.days.add(want)        # don't ask again until it's stale
                        forecast.fetched = forecast.fetched or time.time()
                    clock_minute = None                 # redraw the ring
                elif kind == "quota":
                    quota = value or False
                    if status_open:
                        show_status()
                elif kind == "poll":
                    last = value if value is not None else pulse.Result(pulse.NO_NETWORK)
                    was_paired, old_link = poll_ctx or (link.paired, None)
                    print("pompom:", last)
                    before = last_ok[0] if last_ok else None
                    was_asked, asked = asked, False
                    better = False
                    if last.status == pulse.OK:
                        was = FACES.index(mood)
                        mood = mood_for_score(last.score)   # its mood IS this reading's band
                        idx = FACES.index(mood)
                        better = idx < was            # FACES runs best to worst
                        last_ok = (last.score, time.ticks_ms())
                        if not link.fake:             # pretend air is never written down
                            hist.add(last.score)      # filed only once the clock is set
                            save_last(last.score)
                        wait = max(last.ttl or POLL_IDLE, POLL_IDLE)
                    elif last.status == pulse.UNPAIRED:
                        link.ensure_token()       # rotates a stale unclaimed QR
                        wait = POLL_UNPAIRED
                    elif last.status == pulse.THROTTLED:
                        wait = last.retry_after or POLL_MIN
                    elif last.status == pulse.NO_NETWORK:
                        wait = POLL_NO_WIFI
                    else:
                        wait = POLL_RETRY
                    if last.status != pulse.OK:
                        problem = (problem_word(link, last), time.ticks_ms())
                    next_poll = time.ticks_add(time.ticks_ms(), int(wait * 1000))
                    changed = (link.paired != was_paired) or (not link.paired and link.pair_link() != old_link)
                    if was_asked:
                        # the child's sniff: an answer about THIS place, straight away, whatever
                        # its slower mood is doing
                        sniff_ready = time.ticks_add(time.ticks_ms(), SNIFF_REST * 1000)
                        saying_until = time.ticks_add(time.ticks_ms(), SPEECH_FOR * 1000)
                        if last.status == pulse.OK:
                            fact_after = (last.score, before)   # once it's said its piece, maybe a fact
                        key = None
                        if last.status == pulse.OK and walk_now is not None:
                            # on a walk a sniff somewhere new turns something up
                            key = walk_now.sniffed(last.score, walk.ANYWHERE if link.fake else link.last_place)
                        walk_own = False
                        last_verdict = reactions.sniff_verdict(last.score, before) if last.status == pulse.OK else None
                        if key:
                            shelf.add(key)
                            found, saying = key, walk.found_words(key, last.score)
                            if awake and not status_open and not page and not panel:
                                reactions.found(draw, key, saying, voice, mood in ("thriving", "happy"))
                            else:
                                voice.say("jingle", voice.CHIRP)   # in a pocket: the child still hears it
                        elif last.status == pulse.OK:
                            saying, pose, clip = reactions.sniff_verdict(last.score, before)
                            if awake and not status_open and not page and not panel:
                                draw(pose)
                                if clip:
                                    voice.say(clip)
                        else:
                            saying = ("Switch on the phone's hotspot!" if any(n.get("phone") for n in link.networks) and not link.online()
                                      else "Can't smell a thing just now.")
                            if awake and not status_open and not page and not panel:
                                draw("look_r")
                    elif awake and (changed or last.status == pulse.OK or status_note(last) or wifi_note(link)):
                        show()
                    if not was_asked and last.status == pulse.OK and awake and not status_open and not page and not panel:
                        reactions.on_air_change(None if before is None else last.score - before,
                                                last.score, voice, better)

        # -- being petted: the animation runs while strokes keep coming, and a little after --
        if petting:
            if time.ticks_diff(now, pet_until) >= 0 or not on_her_now():
                petting = False
                if awake and not status_open and not page and not panel:
                    show()
            elif time.ticks_diff(now, next_pet_frame) >= 0:
                next_pet_frame = time.ticks_add(time.ticks_ms(), PET_FRAME_MS)
                reactions.petting(draw, mood, pet_tick)
                pet_tick += 1

        # -- while the child's sniff is in flight its nose bobs; afterwards its words fade and the
        #    button refills --
        on_him = awake and not status_open and not page and not panel and link.paired
        if asked and replay_at is not None and time.ticks_diff(now, replay_at) >= 0:
            asked, replay_at = False, None                                       # the repeated sniff: same answer
            saying, pose, clip = last_verdict
            saying_until = time.ticks_add(time.ticks_ms(), SPEECH_FOR * 1000)
            if on_him:
                draw(pose)
            if clip:
                voice.say(clip)
        elif asked and on_him and time.ticks_diff(now, next_sniff_frame) >= 0:
            sniff_tick += 1
            next_sniff_frame = time.ticks_add(time.ticks_ms(), SNIFF_FRAME_MS)   # from the frame's START:
            reactions.sniffing(draw, sniff_tick)                                 # drawing takes most of it
        if saying and time.ticks_diff(now, saying_until) >= 0:
            saying, found = None, None
            if fact_after is not None:
                # its verdict is said: now and then it adds something worth knowing
                score_now, score_before = fact_after
                fact_after = None
                if on_him and not tour and not asked:
                    day, when = local_time()
                    fact = book.next(score_now, score_before, walk_now is not None, when,
                                     time.ticks_ms(), time.ticks_diff, day)
                    if fact:
                        explain(facts.PAGES[fact])
                        voice.say("chirp", voice.CHIRP)
            if on_him:
                show()

        # -- lift-to-wake / set-down-to-doze --
        dev = deviation(accel)
        if awake:
            # while awake, even faint hand-held jitter keeps it up; only real
            # desk-flat stillness (below STILL_THRESH) lets the timer run down
            if dev > STILL_THRESH:
                last_move = now
                handled = True
                if panel == "clock" and dev > WAKE_THRESH:
                    clock_stood = now         # a nudge brightens a dim clock
            elif panel == "clock" and (battery and battery[1]):
                pass                      # a clock on the mains stays lit
            elif time.ticks_diff(now, last_move) > int((clock.OFF_AFTER if panel == "clock" else SLEEP_AFTER) * 1000):
                awake = False             # set down & genuinely still -> doze off
                if link.paired and (last_yawn is None or time.ticks_diff(now, last_yawn) > YAWN_EVERY * 1000):
                    last_yawn = now
                    voice.say("yawn")     # now and then it yawns as it nods off
                screen_off()
        elif dev > WAKE_THRESH and not pocketed:   # asleep: needs a proper lift to wake
            last_move = now
            handled = True
            awake = True
            if panel == "clock":
                clock_stood, clock_dim, clock_minute = now, False, None
            show()
            screen_on()

        if job is None:
            time.sleep_ms(20 if awake else 40)    # look often while it's being handled: taps are short
        else:
            time.sleep_ms(6)                      # a job's own slice already took most of the tick

main()
