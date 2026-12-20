# stick.py — AirPet on the M5Stack StickS3: a pocket AirPet for a backpack.
# Deployed as main.py by `just deploy-stick`. The same dog and the same rules as the
# CoreS3 (pompom.py), on a 135 x 240 screen with no touch:
#
#   front button   the main thing on each screen: Sniff on its face, the next find or
#                  fact on the shelf and in the book. Held: unpacking its bag, a find
#                  popping out, a fact told again; on the details, set it up.
#   side button    the next screen: its face, its finds, its air facts, today's air.
#                  Held: the details screen (where the front button turns sound on or off).
#   its body       held calmly it's cuddled; rocked gently, it paddles. Carried along
#                  (walking, a bus, a car) it's out and about by itself, and still for a
#                  while it's home again (outing.py). Left alone the screen goes off; a
#                  button brings it back (a lift did until 4 Nov 2026: it missed too often).
#
# Out of Wi-Fi a sniff goes in its bag, to be scored at home and unpacked (outing.Bag).
#
# The design is the StickS3 section of design/moods.html. Sound starts off: it lives on
# a school bag. Not here, on purpose: the clock (a bedside job) and the week and month
# charts, which stay on the CoreS3.

import gc
import json
import os
import sys
import time

import M5
import machine         # at the top, never inside a function: on this build an import statement inside a function
                       # costs 240 ms at 80 MHz every time it runs (it searches the filesystem first). 2 Nov 2026
try:
    import esp32       # UIFlow2's saved Wi-Fi lives in its NVS: a reset clears it
except ImportError:
    esp32 = None

import stick_faces as sf
import stick_input
import copycat
import history
import walk
import outing
import facts
import settings
import setup
import pulse
import reactions
from shared import (FACES, LABELS, mood_for_score, read_accel, deviation, read_power, software_version, jitter, ago, span,
                    wifi_note, load_config, load_last, save_last, Battery, PowerLog, FlashLog, LAST_PATH)

FRONT, SIDE = "BtnA", "BtnB"     # KEY1 under the screen, KEY2 halfway down the right side
BRIGHT       = 160
QR_BRIGHT    = 45                # the setup QR: at 160 the white bleached the code for an Android camera; 70 was better, 45 better still (1 Nov 2026)
BATTERY_EVERY = 20               # seconds between battery readings; the screen shows the median of the last few
POWER_LOG_EVERY = 10 * 60        # seconds between lines of the power log (a line is ~30 bytes: about 4 KB a day)
POWER_LOG_PATH = "/flash/pompom_power.log"
POWER_LOG_MAX = 4 * 1024         # past this the older half goes: flash is tight on the stick (one 4 KB block; 16 KB free on 2 Nov 2026)
DAY_LOG_PATH = "/flash/pompom_day.log"   # one line per thing that happened, so a day out can be read back (`just day-report`)
DAY_LOG_MAX  = 8 * 1024          # about a busy day; the older half goes past this. No network names, no scans. Two blocks: flash is tight
SNIFF_LOG_PATH = "/flash/pompom_sniffs.log"   # where each sniff was, for `just sniff-map`: the one file with places in it
SNIFF_LOG_MAX = 16 * 1024        # about 250 sniffs; the older half goes past this
LOG_FLUSH_LINES = 40             # asleep with this many log lines waiting, write them (a bag on an outing logs a lot)
BAG_TRIES    = 3                 # a bag sniff the server refuses this often is dropped, or it blocks the rest
TX_POWER     = 15              # dBm, down from the radio's 20. 15 Oct 2026: it restarted again and
                                 # again during setup and just after, on USB, with no crash: a power
                                 # dip from the radio is the likeliest cause. One setting for both networks.
OFF_AFTER    = 20                # seconds untouched and the screen goes off
SETUP_OFF_AFTER = 120            # on the setup QR: the screen goes off, and its network rests once no phone is on it.
                                 # Left waiting it ran flat in under two hours (19 Dec 2026); a button brings both back
HANDLED_G    = 0.15              # this far from 1 g and it's been handled, for the 15-minute poll rule. It doesn't wake
                                 # it: lift-to-wake missed too often, so only a button does (4 Nov 2026)
RADIO_REST_S = 30                # nothing to do for this long and the Wi-Fi radio goes off (1 Nov 2026: connected and
                                 # idle it ate most of the charger's 190 mA; it needs it only for a sniff, a poll, its bag, the clock)
BAG_HOME_EVERY = 10 * 60         # with sniffs in its bag and no home Wi-Fi in range, look for it again this often
WARM_EVERY   = 60                # a button wake brings the radio back ahead of the sniff that often follows, at most this often
SLOW_MHZ, FAST_MHZ = 80, 240     # the CPU clock asleep with nothing to do, and otherwise (None: leave it alone)
STATUS_LED   = False             # the power chip's green LED: off (1 Nov 2026; a few mA, and it glows all night)
DOZE_MS      = 60                # asleep on battery with nothing to do, the CPU light-sleeps this long between looks at the
                                 # accelerometer and the buttons (None: never). Short, because a click
                                 # lasts 80-300 ms and must land on a look; 250 missed it (review, 1 Nov 2026). Not on
                                 # USB: light sleep drops the USB serial link
FULL_TICK_MS = 1000              # asleep, the housekeeping (timers, polls, the radio, drawing) runs this often; every doze is
                                 # only a look at the buttons and the accelerometer, so the awake slice of a 60 ms cycle stays small
POLL_NO_WIFI_MAX = 30 * 60       # off Wi-Fi, unasked polls back off from POLL_NO_WIFI by doubling, up to this
MENU         = ("sound", "walk", "copycat", "bag", "shelf", "book", "today", "tricks", "details", "back")   # side steps down it, front picks (6 Nov 2026)
REMARK_GAP_S = 45 * 60          # its unprompted words about the air (see remark): at least this far apart...
REMARKS_PER_DAY = 6             # ... and this many a day at most
BACK_AFTER   = 60                # any other screen goes back to its face after this long
POLL_MIN     = 15 * 60
POLL_IDLE    = 3 * 60 * 60
POLL_UNPAIRED, POLL_RETRY, POLL_NO_WIFI = 20, 5 * 60, 60
SNIFF_REST   = 20                # pressed again within this, the same answer and no credit spent
REPLAY_MS    = 1300
SPEECH_FOR   = 4
FRAME_MS     = 120               # the beat of every flip-book
BELLY_FRAMES = 42                # cuddled this many frames (about five seconds): paws up for a belly rub
# Tricks, from the menu (7 Nov 2026: a way to see every animation): each one in turn,
# named. Zoomies and the shake are drawn only for the moods they come in (thriving, panting),
# so Tricks borrows those pictures whatever its mood: (caption, art folder or None, poses).
TRICKS = (("Head tilt", None, ("tilt_l",) * 4 + ("base",) * 4 + ("tilt_r",) * 4 + ("base",) * 4),
          ("Zoomies!", "thriving", ("zoom_l", "zoom_l", "zoom_up", "zoom_up", "zoom_r", "zoom_r", "zoom_up", "zoom_up") * 2),
          ("Play bow", None, ("bow_up", "bow_up", "bow_dn", "bow_dn") * 3),
          ("Belly rub", None, ("belly_l",) * 4 + ("belly_r",) * 4 + ("belly_l",) * 4 + ("belly_r",) * 4),
          ("Shake it off", "panting", ("shake_l", "shake_r") * 5))
TRICK_FRAMES = [(name, art, pose) for name, art, poses in TRICKS for pose in poses]
TRICK_STARTS = [sum(len(t[2]) for t in TRICKS[:j]) for j in range(len(TRICKS))]   # the frame each trick begins on
ZOOM_SCORE, SHAKE_SCORE = 80, 40 # a sniff this clean sets it racing about; this poor and it shakes it off
SLOW_TICK_MS = 200               # a tick longer than this gets logged: buttons go unseen meanwhile
HINT_SWAP_MS = 3000              # the hint swaps between what a press and a hold do
FACT_HOLD    = 4                 # seconds a finished page waits before the next
JOB_SLICE_MS = 12
SETUP_NETWORKS = 3               # in the setup QR: three, so it stays readable at this size
SEEN_PATH    = "/flash/pompom_seen.json"
# its first outing, explained. No button starts or ends one, so nothing about buttons
TOUR = ("Out we go! While we're on the move, I sniff the air every few minutes.",
        walk.TOUR[1],
        "No Wi-Fi? I keep my sniffs in my bag, and we unpack it at home.")
SNIFFING = ("sniff_in", "sniff", "sniff_in", "sniff", "sniff", "sniff")   # the wrinkly nose
LOG_WOBBLE   = False            # True prints its wobble every couple of seconds, to tune the cuddle (stick_input)

# "Start fresh" (15 Nov 2026): both buttons held (stick_input.BOTH_MS) ask, a held
# front button confirms, and it forgets everything a family gave it and restarts unpaired,
# so a stick can be tested and passed on without a flash. Code, artwork and sounds stay.
FORGET_HOLD_MS   = 3000          # the front button held this long on "Start fresh?" says yes
FORGET_CANCEL_MS = 10000         # left alone this long, it's a no
WDT_MS        = 60000            # the loop unfed this long and the chip restarts it (the longest honest stall, a flash write, is 8 s)
WDT_PARKED_MS = 3600000          # after Ctrl-C (a deploy, a log fetch) or a start given up on: an hour
START_TRIES   = 3                # failed starts in a row before it stops restarting and says so
# Credentials first: switched off part-way, it must come back unpaired. config.py wins over
# saved settings and holds a maker's home; the .new and .tmp are a rewrite a power cut stopped.
FORGET = ("/flash/config.py", "/flash/secrets.py", settings.PATH, pulse.STATE_PATH,
          outing.BAG_PATH, outing.BAG_PATH + ".new", outing.OLD_BAG_PATH, SNIFF_LOG_PATH,
          history.PATH, history.PATH + ".tmp", facts.BOOK_PATH, walk.SHELF_PATH,
          reactions.PREFS_PATH, SEEN_PATH, LAST_PATH, POWER_LOG_PATH, DAY_LOG_PATH, setup.AGAIN_PATH)


def forget_everything(remove=None, nvs=None):
    """Deletes what a family gave it (FORGET) and UIFlow2's saved Wi-Fi. Returns how many
    files went. A missing file is fine: never paired, or never written."""
    remove = remove or os.remove
    gone = 0
    for path in FORGET:
        try:
            remove(path)
            gone += 1
        except OSError:
            pass
    try:
        nvs = nvs or esp32.NVS("uiflow")
        for key in ("ssid0", "pswd0"):
            try:
                nvs.erase_key(key)
            except OSError:
                pass                  # never set
        nvs.commit()
    except Exception as e:            # no esp32 module off the device
        print("stick: couldn't clear UIFlow's Wi-Fi:", e)
    return gone


SPEAKER_REST_MS = 1500            # silent this long and the speaker is switched off

DEMO_SCORES = (78, 72, 61, 44, 33, 29, 41, 58, 70, 83, 86, 74)   # DEMO_TRIP: quiet streets, a main road, a park

class QuietVoice(reactions.Voice):
    """Its voice, with the speaker switched off between sounds. On the StickS3 an idle
    speaker's amplifier hisses (15 Oct 2026: "almost constantly a quiet white noise"),
    so it is on only while it makes a sound, and for a moment after."""
    def __init__(self):
        super().__init__()
        self.on, self.quiet_since = True, None
        self.listening = False                  # copycat has the microphone: the speaker shares its line, so no sounds
        self.rest()

    def wake(self):
        if self.listening:
            return
        if not self.on:
            try:
                M5.Speaker.begin()
                M5.Speaker.setVolume(reactions.VOLUME)
            except Exception as e:
                print("stick: couldn't switch the speaker on:", e)
            self.on = True
        self.quiet_since = None

    def rest(self):
        try:
            M5.Speaker.end()
        except Exception:
            pass
        self.on = False

    def play_file(self, path):
        if self.listening:
            return False
        self.wake()
        return super().play_file(path)

    def play(self, notes):
        if self.muted or self.listening:
            return
        self.wake()
        super().play(notes)

    def tick(self, now):
        if not self.on:
            return
        try:
            playing = M5.Speaker.isPlaying()
        except Exception:
            playing = False
        if playing:
            self.quiet_since = None
        elif self.quiet_since is None:
            self.quiet_since = now
        elif time.ticks_diff(now, self.quiet_since) >= SPEAKER_REST_MS:
            self.rest()


def _load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default

def _save_json(path, data):
    try:
        with open(path, "w") as f:
            json.dump(data, f)
    except OSError as e:
        print("stick: couldn't save", path, e)

def _pressed(name):
    try:
        return bool(getattr(M5, name).isPressed())
    except Exception:
        return False

def quieter_radio(wlan):
    try:
        wlan.config(txpower=TX_POWER)
    except Exception as e:
        print("stick: couldn't lower the Wi-Fi power:", e)

def setup_note(portal):
    """A setup phase for the day log; a failed join says what the radio and a scan found,
    never the network's name."""
    d = portal.fail_detail
    if portal.phase != "failed":
        return portal.phase
    if not d:
        return "failed %s" % portal.fail_code      # after the join: pairing's own code
    found = "rssi=%s ch=%s auth=%s" % (d.get("rssi"), d.get("channel"), d.get("auth")) if d.get("seen") else "not seen"
    return "failed %s status=%s tries=%s %s" % (portal.fail_code, d.get("status"), d.get("tries"), found)


def why_started():
    try:
        return {1: "power on (or a brownout)", 2: "hard reset", 3: "watchdog", 4: "deep sleep", 5: "soft reset"}.get(
            machine.reset_cause(), "unknown")
    except Exception:
        return "unknown"

def backlight(level):
    try:
        M5.Lcd.setBrightness(level)
    except Exception:
        pass

def panel(on):
    """The display panel: only its backlight is switched, not the panel itself. Panel power
    save (M5.Lcd.powerSaveOn) was tried on 2 Nov 2026 and the screen stayed dark after a
    lift woke it; it saved nothing measurable, so it is gone."""
    pass

PM1_ADDR, PM1_PWR_CFG, PM1_LED_BIT = 0x6E, 0x06, 0x10   # the M5PM1 power chip, its power register, its LED control bit

def grove_power(on):
    """The 5 V output to the Grove port. The firmware boots with it ON, and it is a boost
    converter running off the battery: with it on, the cell sat at 3.7 V on the charger and
    the charger said "not charging"; off, the voltage rose 40 mV at once and 10 mV a minute
    (1 Nov 2026). The stick has nothing on that port, so it is off."""
    try:
        M5.Power.setExtOutput(on)
    except Exception as e:
        print("stick: couldn't switch the Grove 5 V:", e)

def status_led(on):
    """The green LED is the M5PM1 power chip's own (its manual: "proprietary LED self-control
    logic"). M5.Power.setLed() reports success and does nothing to it on the StickS3 (1 Nov
    2026); clearing bit 4 of its power register over I2C turns it off (the bit is set again
    by any reset, so this runs at every boot). Only that bit is touched: its neighbours are
    the 3.3 V rails and charging."""
    try:
        bus = machine.I2C(0, scl=machine.Pin(48), sda=machine.Pin(47), freq=100000)
        v = bus.readfrom_mem(PM1_ADDR, PM1_PWR_CFG, 1)[0]
        want = (v | PM1_LED_BIT) if on else (v & ~PM1_LED_BIT)
        if want != v:
            bus.writeto_mem(PM1_ADDR, PM1_PWR_CFG, bytes([want]))
    except Exception as e:
        print("stick: couldn't set the status LED:", e)

DOZE_STATS = [0, 0, 0, 0, 0, 0, 0]   # light sleeps asked for, ms they took, ones that raised, then how many ran
                                     # under 80 ms, 80-300, 300-3000, over 3 s, and the longest (see doze_summary)

DOZE_LONGEST = [0]

def doze(ms):
    """Light sleep: the CPU stops, RAM and the clock keep going, the timer wakes it. (A key
    wake was tried as a falling-edge irq and does nothing on this port; the short timer
    is what catches a click.) Timed: a call that comes straight back, or raises, is a doze
    that never happened, and the power sample must say so (2 Nov 2026: dozing "100%" it
    still drew the awake rate)."""
    t0 = time.ticks_ms()
    try:
        machine.lightsleep(ms)
    except Exception as e:
        DOZE_STATS[2] += 1
        if DOZE_STATS[2] < 3:
            print("stick: couldn't doze:", e)
        time.sleep_ms(ms)
    took = time.ticks_diff(time.ticks_ms(), t0)
    DOZE_STATS[0] += 1
    DOZE_STATS[1] += took
    DOZE_STATS[3 if took < 80 else 4 if took < 300 else 5 if took < 3000 else 6] += 1
    if took > DOZE_LONGEST[0]:
        DOZE_LONGEST[0] = took

_REAL_PRINT = print

def _quiet(*a, **k):
    pass

def console(on):
    """Prints go to the USB serial console. With no host attached its buffer never drains,
    and every light sleep after a print then waits on it (2 Nov 2026: 285 ms for a 60 ms
    doze, and the awake draw all night). So on battery it says nothing: print in every
    module becomes a no-op until USB is back. The day log is the record that matters."""
    fn = _REAL_PRINT if on else _quiet
    globals()["print"] = fn
    for name in ("pulse", "shared", "setup", "settings", "outing", "walk", "facts", "history", "reactions", "stick_faces", "stick_input"):
        m = sys.modules.get(name)
        if m is not None:
            try:
                setattr(m, "print", fn)
            except Exception:
                pass

def cpu_clock(mhz):
    """Set the CPU clock (80 asleep with nothing to do, 240 otherwise); None leaves it."""
    if mhz is None:
        return
    try:
        if machine.freq() != mhz * 1000000:
            machine.freq(mhz * 1000000)
    except Exception as e:
        print("stick: couldn't set the CPU clock:", e)


class Pet:
    def __init__(self, cfg, link):
        self.cfg, self.link = cfg, link
        self.can_poll = link.paired
        self.hist = history.History()
        self.voice = QuietVoice()
        try:
            open(reactions.PREFS_PATH).close()
        except OSError:
            self.voice.muted = True             # quiet until someone turns it up: classrooms
        self.score = None if link.fake else load_last()
        self.mood = mood_for_score(self.score) if self.score is not None else "happy"
        self.shelf_ = walk.Shelf(save=not link.fake)
        self.book_ = facts.Book(save=not link.fake)
        self.seen = _load_json(SEEN_PATH, {})
        self.buttons, self.body = stick_input.Buttons(), stick_input.Body()
        now = time.ticks_ms()
        self.screen, self.screen_since = "face", now
        self.shelf_at, self.book_at, self.menu_at = 0, 0, 0
        self.awake, self.last_touch = True, now
        self.anim, self.frame, self.next_frame = None, 0, now   # a flip-book: sniff, pat, paddle, hop, find, pop
        self.rocking_until = 0
        self.cuddle_until = 0
        self.next_wobble_log = 0
        self.saying, self.saying_until, self.pose = None, 0, "base"
        self.badge = None
        self.tour = None                        # [title, pages, page, words shown, next word at, page done at]
        self.out = None                         # an outing.Outing while it's out and about
        self.motion = outing.Motion(now)
        self.bag = outing.Bag(save=not link.fake)
        self.bag_at, self.next_bag = None, now  # the bag sniff being scored, and when to try the next
        self.bag_place = None                   # where the last sniff was bagged (Wi-Fi fingerprint, memory only)
        link.tx_power = TX_POWER                # re-applied each time the radio comes back on
        self.after_join = None                  # "poll" or "bag": what a join job was for (None: a warm-up)
        self.next_warm = now                    # the earliest a button wake may bring the radio back
        self.radio_idle_since = now             # when the job queue last emptied (the radio goes off RADIO_REST_S later)
        self.asked, self.walk_own = False, False
        self.sniff_ready, self.last_verdict, self.replay_at = now, None, None
        self.fact_after = None
        self.next_poll, self.last_poll, self.handled = now, None, False
        self.no_wifi_wait = POLL_NO_WIFI        # the next unasked poll after one with no network; doubles while it goes on
        self.job, self.job_kind, self.queue = None, None, []
        self.battery, self.next_battery = Battery(), now      # smoothed; read every BATTERY_EVERY
        self.flush_due, self.state_due = False, False
        self.remark_day, self.remarks, self.remarked_at = None, 0, None   # its unprompted words: see remark
        self.copy = None                        # copycat: what it heard, in memory only, while the game lasts
        self.from_trip = False                  # today's chart opened from the trip page: a press goes back to its face
        self.forget_step = 0                    # tenths of the hold that says yes on "Start fresh?"
        self.forget_setup = False               # "Start fresh?" was asked from setup: a no goes back there
        self.setup_dark_at = None               # when the setup QR screen last went dark, for resting its network
        self.score_before = None                # the reading before the last, for "the air's got better"
        self.power_log, self.next_power_log = PowerLog(POWER_LOG_PATH, POWER_LOG_MAX, buffered=True), now
        self.day = FlashLog(DAY_LOG_PATH, DAY_LOG_MAX, buffered=True)   # what happened, for reading back after a day out
        self.sniffs = FlashLog(SNIFF_LOG_PATH, SNIFF_LOG_MAX, buffered=True, collapse=False)   # where, for the map (see sniffed);
                                                                       # never collapsed: two sniffs alike are two dots
        self.doze_tally = {}                    # ms dozed, and ms per reason it wasn't (see dozing)
        self.doze_prev, self.doze_prev_at = None, None
        self.console_on = None                  # prints only with USB attached (see console)
        self.last_full = now                    # the last full tick (see FULL_TICK_MS)
        self.poll_was_handled = False
        self.job_began = None
        self.last = None
        self.last_ok = None
        self.next_blink = time.ticks_add(now, 3000)
        self.next_wag = time.ticks_add(now, 5000)
        self.portal, self.portal_phase = None, None
        self.dirty = True

    # ---- what it looks like now ----
    @property
    def home_news(self):
        """Home with the whole trip worked out and not yet seen: only the trip page empties the bag."""
        return self.out is None and self.bag.ready()

    def hint(self, now):
        swap = (now // HINT_SWAP_MS) % 2
        if self.screen == "face":
            note = self.note()
            if note and (now // HINT_SWAP_MS) % 3 == 2:
                return note
            if self.copy is not None:
                return ("Press: again", "Side: done")[swap] if self.copy["pcm"] is not None else "Listening..."
            return ("Press: our trip" if self.home_news else "Press: sniff", "Side: menu")[swap]
        if self.screen == "menu":
            return ("Side: next", "Front: choose")[swap]
        if self.screen == "shelf":
            nxt = "Press: back" if self.shelf_at == len(walk.ORDER) - 1 else "Press: next"   # the last: home
            return (nxt, "Hold: pop!")[swap] if self.shelf_.counts.get(walk.ORDER[self.shelf_at]) else nxt
        if self.screen == "book":
            nxt = "Press: back" if self.book_at == len(facts.ORDER) - 1 else "Press: next"
            return (nxt, "Hold: read it")[swap] if facts.ORDER[self.book_at] in self.book_.heard else nxt
        if self.screen == "details":
            return ("Press: back", "Hold: set up")[swap]
        if self.screen == "forget":
            return ("Hold: yes", "Side: no")[swap]
        return "Press: back"

    def note(self):
        # a short word on why it can't smell anything, for the hint's third turn. Not "No
        # Wi-Fi": with the radio off between jobs that is its normal state, and a lift showed
        # it for the seconds a join took (1 Nov 2026). The sniff's bubble says it when it matters.
        if not self.can_poll:
            return "Set me up"
        if self.link.fake:
            return "Dummy air"
        if self.last is not None and self.last.status == pulse.FORBIDDEN:
            return "Needs Premium"
        return None

    def show(self, now=None):
        now = time.ticks_ms() if now is None else now
        self.dirty = False
        if not self.awake:
            return
        if self.portal is not None:
            p = self.portal
            if p.phase in ("form", "kick"):
                backlight(QR_BRIGHT)             # dim for the camera: at full the white bleached the QR
                sf.setup_screen(p.phase, setup.setup_link(self.cfg["pair_scheme"], (p.known + p.ssids)[:SETUP_NETWORKS]),
                                can_cancel=self.can_poll)
            else:
                backlight(BRIGHT)
                sf.setup_screen(p.phase, why=p.why, by_app=p.by_app)
            return
        if self.screen == "forget":
            sf.forget(self.forget_step, self.hint(now))
            return
        if self.tour is not None:
            title, pages, page, shown = self.tour[:4]
            sf.fact(title, " ".join(pages[page].split(" ")[:shown]), page, len(pages),
                    "Press: next" if page + 1 < len(pages) else "Press: back")
            return
        if self.screen == "shelf":
            sf.shelf(self.shelf_.counts, self.shelf_at, self.frame if self.anim == "pop" else None, self.hint(now))
        elif self.screen == "book":
            sf.book(facts.ORDER, facts.TITLES, self.book_.heard, self.book_at, self.hint(now))
        elif self.screen == "today":
            sf.today(*self.today_bars(), self.score, self.best_today(), self.hint(now))
        elif self.screen == "details":
            sf.details("AirPet", self.detail_rows(now), self.hint(now))
        elif self.screen == "menu":
            sf.menu(self.menu_labels(), self.menu_at, self.mood, self.hint(now))
        elif self.screen == "unpack":
            _, scores, _, finds = self.bag.summary()
            trip = self.bag.trip()
            known = [(v, self.clock_of(t)) for t, v in trip if v is not None]
            best = max(known, key=lambda m: m[0]) if known else None
            worst = min(known, key=lambda m: m[0]) if known else None
            sf.outing(self.clock_of(trip[0][0]) if trip else None, self.clock_of(trip[-1][0]) if trip else None,
                      scores, best, worst, finds, self.mood)
        else:
            self.show_face(now)

    def show_face(self, now):
        pose, hearts, lead = self.pose, None, self.out is not None
        art = "yucky_walk" if lead and self.mood == "yucky" else None
        well = self.mood in ("thriving", "happy")
        if self.anim == "sniff":
            pose = SNIFFING[self.frame % len(SNIFFING)]
        elif self.anim == "hop":
            pose = "hop_up" if self.frame % 2 else "hop_dn"
        elif self.anim == "find":
            pose = "joy" if well else "base"
        elif self.anim == "cuddle":
            # eyes squeezed shut, hearts rising, and, if it's well, a slow wag; held long
            # enough, paws up for a belly rub
            if self.frame >= BELLY_FRAMES and self.mood != "yucky":   # the poorly dog lies in bed: no belly rub poses
                pose = "belly_l" if (self.frame // 4) % 2 else "belly_r"
            else:
                pose = ("joy_up" if (self.frame // 3) % 2 else "joy_dn") if well else "joy"
            hearts = self.frame
        elif self.anim == "tilt":                # listening (copycat): its head tilts one way, then the other
            pose = ("tilt_l", "base", "tilt_r", "base")[(self.frame // 4) % 4]
        elif self.anim == "zoom":                # zoomies: dashing side to side with a bounce between
            pose = ("zoom_l", "zoom_up", "zoom_r", "zoom_up")[(self.frame // 2) % 4]
        elif self.anim == "bow":                 # a play bow before walkies, tail going
            pose = "bow_up" if (self.frame // 2) % 2 else "bow_dn"
        elif self.anim == "shake":               # shaking off poor air
            pose = "shake_l" if self.frame % 2 else "shake_r"
        elif self.anim == "tricks":              # every animation in turn, named (menu: Tricks)
            name, folder, pose = TRICK_FRAMES[min(self.frame, len(TRICK_FRAMES) - 1)]
            art = folder or (art if self.mood != "yucky" else "happy")   # the poorly dog lies in bed: borrow happy
        elif self.anim == "paddle":
            pose = reactions.PADDLE[self.frame % len(reactions.PADDLE)]
            hearts = self.frame
        elif self.anim == "trot":
            pose = reactions.TROT[(self.frame if well else self.frame // 2) % 4]
        elif self.anim == "wag":
            pose = "wag_up" if self.frame % 2 == 0 else "wag_dn"
        speech = self.saying if self.saying else ("Out we go!" if self.anim == "hop" else None)
        if self.anim == "tricks":
            speech = TRICK_FRAMES[min(self.frame, len(TRICK_FRAMES) - 1)][0]
        sf.face(self.mood, pose, LABELS[self.mood], self.score,
                hint=None if speech else self.hint(now), speech=speech,
                bag=(len(self.bag), self.bag.ready()) if lead or len(self.bag) else None, lead=lead,
                hearts=hearts, badge=self.badge, art=art, where="out" if lead else "home",
                battery=self.battery.shown())

    def today_bars(self):
        hours, hour = self.hist.day()
        bars = []
        for j in range(12):
            got = [v for v in hours[2 * j:2 * j + 2] if v is not None]
            bars.append(round(sum(got) / len(got)) if got else None)
        return bars, hour // 2

    def best_today(self):
        hours, _ = self.hist.day()
        known = [(v, h) for h, v in enumerate(hours) if v is not None]
        if not known:
            return "No readings yet today"
        v, h = max(known)
        when = "midnight" if h == 0 else "noon" if h == 12 else ("%dam" % h if h < 12 else "%dpm" % (h - 12))
        return "Best: %d at %s" % (round(v), when)

    def detail_rows(self, now):
        level, powered = self.battery.shown() or (None, False)
        ssid, rssi, _ = self.link.wifi_info()
        # the same smoothed level as its face (the raw one jumps), and no charging word: the
        # board's charging flag flickers on the charger (1 Nov 2026). Volts and the flag are in the log.
        rows = [("Battery", "%s%%, %s" % ("?" if level is None else level, "on USB" if powered else "on battery"))]
        if self.link.fake:
            rows.append(("Wi-Fi", "off: dummy air"))
        elif self.link.resting:
            rows.append(("Wi-Fi", "off till needed"))      # 19 characters fit a row
        else:
            rows.append(("Wi-Fi", "%s, %s dBm" % (ssid, rssi) if ssid else (wifi_note(self.link) or "not connected")))
        rows.append(("Air", "not checked yet" if self.last_ok is None else "%d, %s" % (self.last_ok[0], ago(now, self.last_ok[1]))))
        due = time.ticks_diff(self.next_poll, now) // 1000
        rows.append(("Next check", "any moment" if due <= 0 else "in " + span(due)))
        rows.append(("Sound", "off" if self.voice.muted else "on"))
        rows.append(("Software", software_version()))
        return rows

    # ---- what it does ----
    def go(self, screen, now):
        if screen != "today":
            self.from_trip = False
        self.screen, self.screen_since = screen, now
        self.anim = None
        self.dirty = True

    def start(self, anim, now):
        self.anim, self.frame, self.next_frame = anim, 0, time.ticks_add(now, FRAME_MS)
        self.dirty = True

    def press(self, button, kind, now):
        self.last_touch = now
        if button == "both":                     # a grown-up's reset, from anywhere, asleep or in setup
            self.ask_forget(now)
            return
        if self.screen == "forget":
            if button == "side":
                self.forget_cancel(now)          # no
            return                               # the front button's hold is timed in forget_tick
        if not self.awake:
            if self.portal is not None:          # back to the QR, with its network up again
                self.wake(now, "setup")          # not "button": that would say a remark nobody sees
                self.setup_dark_at = None
                if self.portal.resting:
                    self.portal.wake(now)
                    quieter_radio(self.portal.ap or self.link.wlan)   # the station side may be off
                self.dirty = True
                return
            self.wake(now, "button")
            self.warm_radio(now)                 # a sniff often follows: start the join now
            return
        if self.portal is not None:
            if button == "front" and kind == "hold" and self.can_poll:
                self.close_setup()
                self.dirty = True
            elif button == "front" and kind == "press" and self.portal.phase in ("form", "wifi_ok"):
                self.portal.kick()             # brings its network back, for the web page's sign-in sheet
            return
        if self.tour is not None:
            # telling something: the front button turns to the next page, and after the last
            # takes it back to its face; the side button stops the fact
            t = self.tour
            if button == "front" and t[2] + 1 < len(t[1]):
                t[2], t[3], t[4], t[5] = t[2] + 1, 1, time.ticks_add(now, walk.TOUR_WORD_MS), None
                self.dirty = True
            else:
                self.end_tour()
                if button == "side" and kind == "hold":
                    self.go("face", now)         # held: straight back to its face, as everywhere
            return
        if button == "side":
            self.copy_stop()
            # the menu (6 Nov 2026): from its face the side button opens it, in it the
            # side button steps down it, and anywhere it opened it goes back to its face
            if kind == "hold":
                self.go("face", now)             # held anywhere: straight back to its face
            elif self.screen == "menu":
                self.menu_at = (self.menu_at + 1) % len(MENU)
                self.dirty, self.screen_since = True, now   # still looking: not back to its face after BACK_AFTER
            elif self.screen == "face":
                self.menu_at = 0                 # sound first: quick to reach in a classroom
                self.go("menu", now)
            else:
                self.go("menu", now)             # back to the menu, at the item it was on
            return
        s = self.screen
        if s == "menu":
            self.choose(MENU[self.menu_at], now)
            self.screen_since = now
            return
        if s == "face":
            if self.anim == "tricks":
                if kind == "press":              # on to the next trick; after the last, done
                    later = [f for f in TRICK_STARTS if f > self.frame]
                    if later:
                        self.frame, self.next_frame, self.dirty = later[0], time.ticks_add(now, FRAME_MS), True
                    else:
                        self.anim, self.dirty = None, True
                return
            if kind == "press" and self.home_news and self.copy is None \
                    and not self.asked and not self.saying and self.anim not in ("hop", "find"):
                self.go("unpack", now)           # home with news: a press shows the trip
                return
            if self.copy is not None:
                if self.copy["pcm"] is not None and kind == "press":
                    self.copy_play(now)          # again, in the other voice
                return
            if self.asked or self.anim in ("hop", "find", "tricks") or self.saying:
                return                         # it finishes what it's doing first
            if kind == "hold":
                if self.bag.ready() and self.out is None:
                    self.go("unpack", now)
                elif len(self.bag):
                    self.say("I'll unpack when we're home.", "base", now)
                else:
                    self.say("Nothing in my bag yet. Let's go out!", "base", now)
            elif self.can_poll:
                self.sniff(now)
            return
        if s == "shelf":
            if kind == "hold":
                had = self.shelf_.counts.get(walk.ORDER[self.shelf_at])
                if had:
                    self.voice.say("jingle", self.voice.CHIRP)
                self.start("pop", now)
            else:
                if self.shelf_at + 1 < len(walk.ORDER):
                    self.shelf_at += 1
                    self.dirty = True
                else:                          # past the last find: back to the menu, from the first next time
                    self.shelf_at = 0
                    self.go("menu", now)
        elif s == "book":
            key = facts.ORDER[self.book_at]
            if kind == "hold" and key in self.book_.heard:
                self.tell(facts.TITLES[key], facts.PAGES[key], now)
            elif kind == "press":
                if self.book_at + 1 < len(facts.ORDER):
                    self.book_at += 1
                    self.dirty = True
                else:                          # past the last fact: back to the menu
                    self.book_at = 0
                    self.go("menu", now)
        elif s == "details":
            if kind == "hold":
                self.open_setup()
            else:
                self.go("menu", now)             # sound moved to the menu (6 Nov 2026)
            self.dirty = True
        elif s == "unpack":
            self.unpack_done(now)
        elif s == "today" and self.from_trip:
            self.from_trip = False
            self.go("face", now)                 # from the trip: back to its face, not the menu
        else:
            self.go("menu", now)
        self.screen_since = now

    def choose(self, item, now):
        """The front button on a menu row."""
        if item == "sound":
            if not self.voice.toggle_mute():
                self.voice.say("chirp", self.voice.CHIRP)   # a little pop to say it can be heard
            self.dirty = True                    # the row says on or off: stay, so it can go straight back
        elif item == "bag":
            if self.bag.ready() and self.out is None:
                self.go("unpack", now)
            else:
                self.go("face", now)
                self.say("I'll unpack when we're home." if len(self.bag) else "Nothing in my bag yet. Let's go out!", "base", now)
        elif item == "copycat":
            self.go("face", now)
            if self.voice.muted:
                self.say("Turn my sound on first!", "look_l", now)
            else:
                self.copy_listen(now)
        elif item == "walk":
            self.go("face", now)                 # so the child sees the lead go on, or come off
            if self.out is None:
                self.say("Walkies!", "joy", now)
                self.set_off(now, walkies=True)  # after the words: its hop, or its first-walk explanation, follows
            else:
                self.home(now)
        elif item == "tricks":
            self.go("face", now)
            self.saying = None
            self.start("tricks", now)
        elif item == "back":
            self.go("face", now)
        else:
            self.go(item, now)

    def menu_labels(self):
        names = {"sound": "Sound: " + ("off" if self.voice.muted else "on"),
                 "walk": "Home time" if self.out is not None else "Walkies", "copycat": "Copycat",
                 "bag": "Bag" + (" (%d)" % len(self.bag) if len(self.bag) else ""),
                 "shelf": "Finds", "book": "Facts", "today": "Today", "tricks": "Tricks", "details": "Details", "back": "Back"}
        return [names[k] for k in MENU]

    def feel(self, ev, now):
        if not self.awake or self.screen != "face" or self.out is not None or self.tour is not None:
            return
        if self.asked or self.saying or self.anim in ("hop", "find", "tricks"):
            return                               # (tricks: it's watched in a calm hand, which is a cuddle)
        if ev == "cuddle":
            if self.anim != "cuddle":
                reactions.pet_sound(self.mood, self.voice)   # one happy noise as it starts
                self.start("cuddle", now)
            self.cuddle_until = time.ticks_add(now, 1200)
        elif ev == "rock":
            if self.anim != "paddle":
                reactions.pet_sound(self.mood, self.voice)
                self.start("paddle", now)
            self.rocking_until = time.ticks_add(now, 1500)

    def sniff(self, now):
        self.saying, self.badge = None, None
        if time.ticks_diff(self.sniff_ready, now) > 0 and self.last_verdict is not None:
            # asked again straight away: the same answer, and no credit spent
            self.asked, self.replay_at = True, time.ticks_add(now, REPLAY_MS)
            self.day.note("sniff", "repeat")
        else:
            self.asked, self.walk_own = True, False
            self.next_poll = now
            self.day.note("sniff", "pressed")
        self.voice.say("sniff")
        self.start("sniff", now)

    def say(self, words, pose, now, seconds=SPEECH_FOR):
        self.saying, self.pose = words, pose
        self.saying_until = time.ticks_add(now, seconds * 1000)
        self.anim = None
        self.dirty = True

    def tell(self, title, pages, now):
        self.tour = [title, pages, 0, 1, time.ticks_add(now, walk.TOUR_WORD_MS), None]
        self.dirty = True

    def end_tour(self):
        self.tour = None
        self.dirty = True

    def set_off(self, now, walkies=False):
        """Out and about: walkies from the menu, or carried along for a while by itself. In
        a bag with the screen off it goes quietly; on show, it hops up and its lead goes on."""
        self.out = outing.Outing(now, self.link.last_place, walkies)
        self.motion.still_from(now)
        print("stick: out and about")
        self.day.note("out", "start walkies" if walkies else "start")
        if not self.awake or self.screen != "face":
            self.dirty = True
            return
        self.out.greeted = True                  # seen setting off: no "we're out" on the next wake
        self.voice.say("bark" if self.mood not in ("panting", "yucky") else "whine", self.voice.CHIRP)
        self.start("bow" if walkies else "hop", now)   # walkies: a play bow first, then the hop
        if not self.seen.get("walk"):
            self.seen["walk"] = True
            _save_json(SEEN_PATH, self.seen)
            self.tell("Out we go!", TOUR, now)

    def home(self, now):
        """Still for a while: the outing is over."""
        self.day.note("out", "end %d min, %d own sniffs, %d finds" % (time.ticks_diff(now, self.out.started) // 60000, self.out.sniffs, len(self.out.finds)))
        self.out, self.badge = None, None
        self.motion = outing.Motion(now)
        self.link.drop_phone()                 # let the phone switch its hotspot off
        if self.cfg.get("demo_trip"):
            self.demo_trip()
        self.next_bag = now                    # home Wi-Fi may be back: look for it now, for its bag
        print("stick: home again")
        if self.awake and self.screen == "face" and self.tour is None and not self.saying:
            self.say(self.news_line("What a trip!") if self.home_news else "What an outing!", "joy", now)
        self.dirty = True

    def news_line(self, opener):
        """Its trip is worked out: point the child at it (three lines of its bubble at most)."""
        return opener + (" Press to see what I found!" if self.bag.summary()[3] else " Press to see how it was!")

    def demo_trip(self):
        """DEMO_TRIP in config.py: a made-up trip over the last hour, already scored, as if
        home Wi-Fi had just worked out its bag. For trying coming home without going out."""
        t = time.time()
        if not history.clock_ok(t):
            return
        saving, self.bag.saving = self.bag.saving, False   # one rewrite later, in the dark, not a write a sniff now
        for j, score in enumerate(DEMO_SCORES):
            when = t - (len(DEMO_SCORES) - j) * 300
            self.bag.add(when, [], j % 3 == 0)   # every third somewhere new, for a find
            self.bag.scored(len(self.bag) - 1, score)
            if not self.link.fake and self.hist.add(score, when, save=False):
                self.state_due = True
        self.bag.saving, self.bag.dirty = saving, True
        self.day.note("bag", "demo trip")

    def unpack_done(self, now):
        """The end of unpacking: the finds go on its shelf, its bag is emptied, and now and
        then a fact about the outing (from its worst air), within the day's ration."""
        _, scores, _, finds = self.bag.summary()
        for x in self.bag.items:
            if x.get("find"):
                self.shelf_.add(x["find"])
        known = [v for v in scores if v is not None]
        self.bag.clear()
        if finds:
            self.voice.say("jingle", self.voice.CHIRP)   # onto its shelf
        self.go("today", now)                    # the day's air, the trip in it (14 Nov 2026)
        self.from_trip = True
        if known:
            day, when = self.local_time()
            key = self.book_.next(min(known), None, True, when, now, time.ticks_diff, day)
            if key:
                self.tell(facts.TITLES[key], facts.PAGES[key], now)

    def wake(self, now, how="other"):
        if not self.awake:
            self.day.note("wake", how)
            if how == "button" and self.out is not None and not self.out.greeted and self.screen == "face":
                self.out.greeted = True          # it set off by itself while nobody looked: show the walk
                self.say("We're out on a walk!", "joy", now)
                self.start("hop", now)           # after the words: say() clears the animation
            elif how == "button" and self.screen == "face" and self.home_news:
                self.say(self.news_line("We're home!"), "joy", now)
                self.start("hop", now)           # after the words: say() clears the animation
            elif how == "button" and self.screen == "face":
                self.remark(now)
        self.awake, self.last_touch = True, now
        panel(True)
        backlight(BRIGHT)
        cpu_clock(FAST_MHZ)
        self.dirty = True

    # ---- copycat: it says it back, squeaky or deep (see copycat.py) ----
    def copy_listen(self, now):
        """Listen for a couple of seconds. The speaker is off first: they share the stick's
        audio line. Nothing is kept beyond this game."""
        self.copy_stop()
        self.voice.rest()
        self.voice.listening = True
        try:
            M5.Mic.begin()
            buf = copycat.listen_buffer()
            M5.Mic.record(buf, copycat.RATE)
        except Exception as e:
            print("stick: couldn't listen:", e)
            self.mic_off()
            self.say("I can't hear just now.", "look_r", now)
            return
        self.copy = {"buf": buf, "pcm": None, "voice": 0, "began": now, "until": time.ticks_add(now, copycat.LISTEN_MS + 500)}
        self.say("Say something!", "look_l", now, seconds=copycat.LISTEN_MS // 1000 + 1)
        self.start("tilt", now)                  # after the words: say() clears the animation
        self.day.note("copycat")

    def copy_tick(self, now):
        c = self.copy
        if c is None or c["pcm"] is not None:
            return
        try:
            busy = M5.Mic.isRecording()
        except Exception:
            busy = False
        took = time.ticks_diff(now, c["began"])
        # the whole listen, then done: the recording flag read false for a moment as it began (6 Nov 2026)
        if took < copycat.LISTEN_MS or (busy and time.ticks_diff(now, c["until"]) < 0):
            return
        self.mic_off()
        gc.collect()                             # first: a collection inside prepare took it from 0.25 s to 0.8 s (6 Nov 2026)
        pcm = copycat.prepare(c["buf"])
        c["buf"] = None                          # the raw recording goes at once
        if pcm is None:
            self.copy = None
            self.say("I didn't hear anything.", "look_r", now)
            return
        c["pcm"] = pcm
        self.copy_play(now)

    def copy_play(self, now):
        c = self.copy
        speed, words = copycat.VOICES[c["voice"]]
        self.voice.wake()
        try:
            M5.Speaker.playRaw(c["pcm"], int(copycat.RATE * speed), False, 1, 0, True)
        except Exception as e:
            print("stick: couldn't say it back:", e)
        self.say(words, "joy", now)
        self.start("wag", now)
        c["voice"] = 1 - c["voice"]              # the next press: the other voice

    def mic_off(self):
        try:
            M5.Mic.end()
        except Exception:
            pass
        self.voice.listening = False

    def copy_stop(self):
        if self.copy is not None:
            if self.copy["pcm"] is None:
                self.mic_off()
            else:
                try:
                    M5.Speaker.stop()            # before its buffer goes: a freed buffer mid-play is noise
                except Exception:
                    pass
        self.copy = None                         # what it heard goes with the game

    def remark(self, now):
        """Now and then on waking, a word about the air from its last reading (6 Nov 2026,
        a young tester): no sniff and no credit, rationed so it stays a surprise."""
        if self.last_ok is None or self.saying or self.asked or self.tour is not None or self.link.fake:
            return
        day = self.local_time()[0]
        if day != self.remark_day:
            self.remark_day, self.remarks = day, 0
        if self.remarks >= REMARKS_PER_DAY or (self.remarked_at is not None and
                time.ticks_diff(now, self.remarked_at) < REMARK_GAP_S * 1000):
            return
        hours = time.ticks_diff(now, self.last_ok[1]) / 3600000
        said = reactions.air_remark(self.last_ok[0], self.score_before, hours, jitter)
        if said:
            if self.score_before is not None and said[0] in reactions.CHANGE_WORDS:
                self.score_before = None         # a change is news once: then the band's lines
            self.remarked_at, self.remarks = now, self.remarks + 1
            self.say(said[0], said[1], now)
            self.day.note("remark", said[0])

    def sleep(self):
        self.copy_stop()
        self.awake = False
        self.day.note("sleep")
        backlight(0)
        panel(False)
        self.flush_due = True                    # the screen is dark: a slow write now goes unseen
        if self.screen in ("unpack", "menu"):    # left on the unpack page in a bag, it must still be able to set off
            self.go("face", time.ticks_ms())
        if self.job is None and not self.queue:
            cpu_clock(SLOW_MHZ)                  # screen off, nothing in flight: no need to run flat out

    # ---- start fresh: forget the family and wait to be set up again ----
    def ask_forget(self, now):
        self.forget_setup = self.portal is not None
        if self.portal is not None:
            self.close_setup()
        self.copy_stop()
        self.tour = None
        self.wake(now, "reset")
        self.go("forget", now)
        self.day.note("reset", "asked")

    def forget_tick(self, now):
        """On "Start fresh?": the front button held FORGET_HOLD_MS says yes (a bar fills
        meanwhile), and nothing for FORGET_CANCEL_MS is a no."""
        held = self.buttons.held_for("front", now)
        if held is not None and held >= FORGET_HOLD_MS:
            self.forget(now)
        elif held is not None:
            step = held * 10 // FORGET_HOLD_MS           # the bar moves in tenths: a redraw each
            if step != self.forget_step:
                self.forget_step, self.dirty = step, True
        else:
            if self.forget_step:
                self.forget_step, self.dirty = 0, True   # let go early: the bar empties
            if time.ticks_diff(now, self.screen_since) >= FORGET_CANCEL_MS:
                self.day.note("reset", "timed out")
                self.forget_cancel(now)

    def forget_cancel(self, now):
        """A no: back to setup if that's where it was, or it isn't set up (or nothing would
        bring the QR back), else to its face."""
        self.go("face", now)
        if self.forget_setup or not self.can_poll:
            self.open_setup()

    def forget(self, now):
        sf.message("Starting fresh", ["Forgetting...", "", "Keep me on."])
        backlight(BRIGHT)
        self.voice.rest()
        gone = forget_everything()
        print("stick: forgot everything (%d files), restarting" % gone)
        machine.reset()                  # buffered logs go unwritten: they were the family's

    # ---- setup: its own network and a QR for the AirTrack app ----
    def restart_into_setup(self):
        """A setup failed after joining a network: restart, which frees the sockets the firmware
        kept (see setup.Portal._restart), and come back to setup."""
        sf.message("Trying again", ["One moment..."])
        backlight(BRIGHT)
        self.day.note("setup", "restarting")
        self.flush_logs()
        setup.ask_again()
        machine.reset()

    def open_setup(self):
        # the scan and its own network take a few seconds: say so first, or a held
        # button looks as if it did nothing (3 s of the details screen, 15 Oct 2026)
        sf.message("Set me up", ["Getting ready..."])
        backlight(BRIGHT)
        known = [n["ssid"] for n in self.cfg["networks"]]
        try:
            here = self.link.wifi_info()[0]
            if here and here not in known:
                known.insert(0, here)
        except Exception:
            pass
        self.portal = setup.Portal(self.link, [], scanner=self.link.scan_names, known=known)
        self.portal.ssids = [] if self.link.fake else self.link.scan_names()
        self.portal.version = software_version()[:40]
        self.portal.open()
        quieter_radio(self.link.wlan)    # its own network has just come up: keep the cap
        self.portal_phase, self.setup_dark_at = None, None
        self.dirty = True
        print("stick: setup mode: join", setup.AP_NAME)

    def close_setup(self):
        if self.portal is not None:
            self.portal.close()
        self.portal, self.portal_phase = None, None
        backlight(BRIGHT)                        # the QR screen had dimmed it
        self.go("face", time.ticks_ms())

    def setup_tick(self, now):
        p = self.portal
        going = p.tick(now)
        if p.restart:
            self.restart_into_setup()
            return
        if p.phase != self.portal_phase:
            self.portal_phase = p.phase
            self.dirty = True
            if not self.awake:
                self.wake(now, "setup")
            self.last_touch = now                # setup keeps the screen on
            self.day.note("setup", setup_note(p))
            self.flush_due = True                # setup is where it browned out: keep what led up to it
            if p.phase == "wifi_ok" and p.wifi:
                kept = settings.load()
                settings.save({"networks": p.wifi["networks"], "token": kept["token"], "api_base": p.wifi["api_base"],
                               "pair_scheme": p.wifi["pair_scheme"], "home": kept["home"]})
                self.cfg["networks"] = settings.merge_networks(p.wifi["networks"], self.cfg["networks"])
        if not going and time.ticks_diff(now, p.finished_at) >= 2500:
            kept, had = p.result, settings.load()
            settings.save({"networks": kept["networks"], "token": kept["token"], "api_base": kept["api_base"],
                           "pair_scheme": kept["pair_scheme"], "home": had["home"]})
            self.cfg["networks"] = settings.merge_networks(kept["networks"], self.cfg["networks"])
            self.link.token = kept["token"]
            self.can_poll = True
            self.close_setup()
            self.next_poll = now
        elif p.phase == "failed" and p.finished_at is not None and time.ticks_diff(now, p.finished_at) >= 20000:
            p.retry()
        # waiting on the QR with nobody about: the screen goes off, then, a while later, its network
        # rests. The wait counts from the screen going off: someone who scanned the QR just before
        # still needs the network when their phone comes to join it.
        if p.phase == "form":
            idle = SETUP_OFF_AFTER * 1000
            if self.awake and time.ticks_diff(now, self.last_touch) >= idle:
                self.sleep()
                self.setup_dark_at = now
            if not self.awake and not p.resting:
                since = self.setup_dark_at if self.setup_dark_at is not None else now
                if p.last_request is not None and time.ticks_diff(p.last_request, since) > 0:
                    since = p.last_request
                if time.ticks_diff(now, since) >= idle and p.joined() == 0:
                    p.rest()
                    self.link.radio_off()            # its station side too: switched on but unjoined, it never dozes
                    self.day.note("setup", "resting")

    # ---- the poll ----
    def local_time(self):
        t = time.time()
        if not history.clock_ok(t):
            return None, None
        y, m, d, hour = history.local(t)[:4]
        return history.key(y, m, d), (m, hour)

    def clock_of(self, t):
        """(hour, minute) in UK time for a timestamp, or None if its clock wasn't set then."""
        if t is None or not history.clock_ok(t):
            return None
        tm = time.localtime(t + history.uk_offset(t))
        return tm[3], tm[4]

    def need_network(self, then):
        """Online already: True, carry on. Otherwise a join job goes on the queue (the
        radio is off between jobs, and out and about a known network may be in range), and
        `then` ("poll" or "bag") says what to do once it has finished."""
        if self.link.online():
            return True
        self.after_join = then
        self.queue.append(("join", self.link.join_job(self.cfg["networks"])))
        return False

    def poll_now(self):
        """The network is there, or isn't: a sniff with none goes in its bag."""
        if self.asked and not self.link.online():
            self.queue.append(("look", self.link.look_job()))   # no network: it goes in its bag
            return
        if not self.link.online() and not self.link.fake:
            self.queue.append(("check", self.link.look_job()))  # a check with no network: maybe the bag (see checked)
            return
        if not self.link.clock_set:
            self.queue.append(("clock", self.link.sync_clock_job()))
        self.queue.append(("poll", self.link.poll_job()))

    def bag_now(self, now):
        """Home again with sniffs in its bag: score them one at a time, for when they were taken."""
        if not self.link.online():               # away all day: look for home no more often than the offline checks
            self.next_bag = time.ticks_add(now, max(BAG_HOME_EVERY, self.no_wifi_wait) * 1000)
            return
        self.bag_at = self.bag.pending()
        x = self.bag.items[self.bag_at]
        self.queue.append(("bag", self.link.score_job(x["aps"], outing.iso(x["t"]) if x.get("t") else None)))

    def warm_radio(self, now):
        """Woken by a button, it brings the radio back before the sniff that often follows, so the
        answer isn't slowed by a join (1 Nov 2026). Not out and about: there it
        sniffs by itself, and a bag that never stops moving would keep the radio on."""
        if not self.link.resting or self.portal is not None or self.link.fake or self.out is not None:
            return
        if self.job is not None or self.queue or time.ticks_diff(now, self.next_warm) < 0:
            return
        self.next_warm = time.ticks_add(now, WARM_EVERY * 1000)
        self.after_join = None
        self.queue.append(("join", self.link.join_job(self.cfg["networks"])))

    def why_not_dozing(self):
        """None if the CPU may light-sleep between ticks, else the reason, in a word. Asleep,
        on battery, radio off, nothing in flight, not out and about (an outing wants the
        accelerometer read often) and not in setup. On USB it never dozes: light sleep
        drops the USB serial link, so deploys would fail, and there is nothing to save."""
        if DOZE_MS is None:
            return "off"
        if self.awake:
            return "awake"
        if self.job is not None or self.queue:
            return "job"
        if self.portal is not None:
            return "setup"
        if self.out is not None:
            return "out"
        if self.link.fake:
            return "fake"
        if not self.link.resting:
            return "radio"
        shown = self.battery.shown()
        if shown is None:
            return "battery?"
        if shown[1]:
            return "usb"
        return None

    def dozing(self):
        """May the CPU light-sleep between ticks? Tallied, so each power sample can say how
        much of the time it dozed and what stopped it when it didn't (the first night out
        ended flat with no way to tell, 2 Nov 2026)."""
        why = self.why_not_dozing()
        now = time.ticks_ms()
        if self.doze_prev is not None:          # the previous answer held until now: tally its time, not a tick
            self.doze_tally[self.doze_prev] = self.doze_tally.get(self.doze_prev, 0) + time.ticks_diff(now, self.doze_prev_at)
        self.doze_prev, self.doze_prev_at = why or "dozed", now
        return why is None

    def flush_logs(self):
        """Write the buffered log lines to flash (see FlashLog for why they wait), and the
        score history and last score a poll left unsaved."""
        self.flush_due = False
        self.day.flush()
        self.power_log.flush()
        self.sniffs.flush()
        self.bag.flush()                         # the bag's scores, and its scans gone once all are scored
        if self.state_due and not (self.bag.queued or self.bag.dirty):
            self.state_due = False               # after the bag's scores: else a power cut re-scores and re-files them
            self.hist.save()
            save_last(self.score)

    def log_tick(self):
        """Called by the main loop after the tick, so a slow write isn't counted as a slow
        tick. Flushes when asked to (going to sleep, a power sample asleep or in setup, a
        setup phase), or while the screen is dark when many lines, a poll's score or the
        bag's scores wait."""
        many = len(self.day.pending) >= LOG_FLUSH_LINES
        if self.flush_due or (not self.awake and (many or self.state_due or self.bag.queued)):
            self.flush_logs()

    def doze_summary(self):
        """"doze=NN% awake:12,radio:3": the share of the time dozed since the last sample,
        then the reasons it didn't with their seconds, most first. Resets the tally."""
        tally, self.doze_tally = self.doze_tally, {}
        total = sum(tally.values()) or 1
        why = sorted(((k, n) for k, n in tally.items() if k != "dozed"), key=lambda kn: -kn[1])
        calls, slept, raised, short, mid, long, huge = DOZE_STATS
        longest, DOZE_LONGEST[0] = DOZE_LONGEST[0], 0
        for i in range(len(DOZE_STATS)):
            DOZE_STATS[i] = 0
        return "doze=%d%% %s ls=%d/%dms err=%d <80:%d <300:%d <3s:%d 3s+:%d max=%dms" % (
            100 * tally.get("dozed", 0) // total, ",".join("%s:%d" % (k, n // 1000) for k, n in why[:3]),
            calls, (slept // calls) if calls else 0, raised, short, mid, long, huge, longest)

    def radio_tick(self, now):
        """Nothing queued for a while: the radio goes off (and the clock down, asleep)."""
        if self.job is not None or self.queue:
            self.radio_idle_since = None
            return
        if self.radio_idle_since is None:
            self.radio_idle_since = now
            if not self.awake:
                cpu_clock(SLOW_MHZ)
        elif not self.link.resting and self.portal is None and not self.link.fake \
                and (not self.link.online() or time.ticks_diff(now, self.radio_idle_since) >= RADIO_REST_S * 1000):
            # connected, the rest waits half a minute for the next job; offline (a failed
            # join) there is nothing to keep the radio on for, so off at once
            self.link.radio_off()
            print("stick: radio off till it needs it")
            self.day.note("radio", "off")
            if self.screen == "details":
                self.dirty = True

    def poll_tick(self, now):
        due = time.ticks_diff(now, self.next_poll) >= 0
        if not due and self.handled and self.last_poll is not None:
            due = time.ticks_diff(now, self.last_poll) >= POLL_MIN * 1000
        if self.out is not None:
            due = False                        # out and about the sniffs are its own, and the child's
        busy = self.job is not None or bool(self.queue)
        if self.asked and not busy and self.replay_at is None:
            due = True
        if self.can_poll and due and not busy:
            self.poll_was_handled = self.handled and time.ticks_diff(now, self.next_poll) < 0   # the 15-minute rule, not the schedule
            self.last_poll, self.handled = now, False
            if self.out is not None:
                self.out.began_sniff(self.walk_own)
                if self.walk_own and self.awake and self.screen == "face" and self.tour is None:
                    self.start("sniff", now)  # its own sniff: the nose goes too
            if self.need_network("poll"):
                self.poll_now()
        elif self.can_poll and not busy and self.out is None and not self.asked \
                and self.bag.pending() is not None and time.ticks_diff(now, self.next_bag) >= 0:
            if self.need_network("bag"):
                self.bag_now(now)

    def jobs_tick(self):
        if self.job is None and self.queue:
            self.job_kind, self.job = self.queue.pop(0)
            self.job_began = time.ticks_ms()
            self.radio_idle_since = None       # (a job may begin and end within one tick: see radio_tick)
            cpu_clock(FAST_MHZ)                # a request or a join: full speed, asleep or not
        if self.job is None:
            return
        finished, value = False, None
        end = time.ticks_add(time.ticks_ms(), JOB_SLICE_MS)
        try:
            while True:
                next(self.job)
                if time.ticks_diff(time.ticks_ms(), end) >= 0:
                    break
                time.sleep_ms(2)
        except StopIteration as done:
            finished, value = True, done.value
        except Exception as e:                 # a job must never take it down
            print("stick: %s job failed:" % self.job_kind, e)
            self.day.note("error", "%s job: %r" % (self.job_kind, e))
            finished = True
        if finished:
            kind, self.job, self.job_kind = self.job_kind, None, None
            if kind == "join":
                took = time.ticks_diff(time.ticks_ms(), self.job_began or time.ticks_ms())
                self.day.note("join", "%s %dms" % ("ok" if self.link.online() else "fail %s" % self.link.wifi_problem, took))
            if not self.queue:
                self.radio_idle_since = time.ticks_ms()   # the rest starts now, not when the last one ended
                gc.collect()                   # a job leaves a lot behind (a thread, TLS buffers): collect now, at full speed,
                                               # rather than in a stall while it dozes at 80 MHz
                if not self.awake:
                    cpu_clock(SLOW_MHZ)        # a job while it slept: back to the slow clock
            if kind == "poll":
                self.answer(value if value is not None else pulse.Result(pulse.NO_NETWORK))
            elif kind == "look":
                self.remembered(value or [])
            elif kind == "check":
                self.checked(value or [])
            elif kind == "bag":
                self.bag_back(value if value is not None else pulse.Result(pulse.NO_NETWORK))
            elif kind == "join":
                then, self.after_join = self.after_join, None
                if then == "poll":
                    self.poll_now()
                elif then == "bag":
                    self.bag_now(time.ticks_ms())

    def remembered(self, aps):
        """An offline sniff is back from its scan: into its bag, to be scored at home."""
        now = time.ticks_ms()
        self.asked = False
        if self.anim == "sniff":
            self.anim = None
        if self.bag.full():
            words = "My bag's full! Let's go home."
            self.day.note("bag", "full")
        else:
            t = time.time()
            new = self.out.moved_on(self.link.last_place) if self.out is not None else False
            for key in self.bag.add(t if history.clock_ok(t) else None, aps, new):
                self.shelf_.add(key)             # an old bag nobody unpacked: its finds aren't lost
            self.bag_place = self.link.last_place
            words = "Ooh! I'll remember this one."
            self.day.note("bag", "kept aps=%d new=%s n=%d" % (len(aps), new, len(self.bag)))
        self.walk_own = False
        self.sniff_ready = time.ticks_add(now, SNIFF_REST * 1000)
        self.last_verdict = (words, "joy", None)     # asked again straight away: the same words
        self.say(words, "joy", now)

    def checked(self, aps):
        """A scheduled check that found no network. Its scan goes in its bag, quietly, if
        it's somewhere new since the last sniff bagged (5 Nov 2026: two hours in one
        place away from home left no point on the map, while ten scans were thrown away).
        Same place, no credit spent. Then the check is answered as offline, as before."""
        if self.asked:                           # Sniff pressed while it scanned: this scan is the child's sniff
            self.remembered(aps)
            return
        place, t = self.link.last_place, time.time()
        # Not on a lit screen (a bag write can stall seconds; the next check, likely asleep,
        # takes it), and not before its clock is set (a credit for a point with no time).
        if aps and place and not self.awake and history.clock_ok(t) and not self.bag.full() and \
                (self.bag_place is None or not walk.same_place(place, self.bag_place)):
            for key in self.bag.add(t, aps, False):
                self.shelf_.add(key)
            self.bag_place = place
            self.day.note("bag", "kept check aps=%d n=%d" % (len(aps), len(self.bag)))
            self.dirty = True
        self.answer(pulse.Result(pulse.NO_NETWORK))

    def sniffed(self, kind, taken, r, via):
        """Where a scored sniff was, for `just sniff-map`: kind, when it was taken ("now", or
        None if its clock wasn't set), score, where the server placed the scan (to ~10 m) and how it was located ("home"
        is config's home, not where it was). Never a scan. Pretend air has no place."""
        if self.link.fake or r.lat is None or r.lon is None:
            return
        if taken == "now":
            t = time.time()
            taken = t if history.clock_ok(t) else None
        self.sniffs.note(kind, "%s\t%s\t%.4f\t%.4f\t%s" % ("-" if taken is None else taken, r.score, r.lat, r.lon, via))

    def bag_back(self, r):
        """A sniff from its bag, scored: keep its score (and pick its find), then the next."""
        now = time.ticks_ms()
        i, self.bag_at = self.bag_at, None
        if i is None or i >= len(self.bag):
            return
        x = self.bag.items[i]
        x["tries"] = x.get("tries", 0) + 1
        if r.status in (pulse.OK, pulse.NO_LOCATION):
            self.bag.scored(i, r.score if r.status == pulse.OK else None)
            if r.status == pulse.OK:
                self.sniffed("bag", x.get("t"), r, "wifi")
                if x.get("t") is not None and not self.link.fake and self.hist.add(r.score, x["t"], save=False):
                    self.state_due = True        # into the day's chart at the hour it was taken; saved in the dark
            if self.home_news and self.awake and self.screen == "face" and self.tour is None \
                    and not self.saying and not self.asked and self.copy is None \
                    and self.anim not in ("tricks", "hop", "find"):
                self.say(self.news_line("We're home!"), "joy", now)   # worked out while it's looked at
            print("stick: a sniff from its bag scored", r.score)
            self.day.note("bag", "scored %s" % r.score)
            self.next_bag = now
        elif r.status not in (pulse.NO_NETWORK, pulse.THROTTLED) and x["tries"] >= BAG_TRIES:
            # the server keeps refusing this one: let it go, or it blocks the whole bag for good
            print("stick: giving up on a sniff from its bag:", r.status)
            self.bag.scored(i, None)
            self.day.note("bag", "dropped %s" % r.status)
            self.next_bag = now
        elif r.status == pulse.THROTTLED:
            self.next_bag = time.ticks_add(now, int((r.retry_after or POLL_MIN) * 1000))
        else:
            self.next_bag = time.ticks_add(now, (POLL_NO_WIFI if r.status == pulse.NO_NETWORK else POLL_RETRY) * 1000)
        self.dirty = True

    def answer(self, last):
        now = time.ticks_ms()
        self.last = last
        print("stick:", last)
        before = self.last_ok[0] if self.last_ok else None
        was_asked, self.asked = self.asked, False
        kind = "asked" if was_asked else ("handled" if self.poll_was_handled else "unasked")
        self.day.note("poll", "%s score=%s aps=%s via=%s %s" % (last.status, last.score, self.link.last_aps, self.link.last_source, kind))
        if last.status == pulse.OK:
            self.sniffed("own" if was_asked and self.walk_own else kind, "now", last, self.link.last_source)
        better = False
        if last.status == pulse.OK:
            was = FACES.index(self.mood)
            self.score_before = before          # the last good reading this session, not one saved days ago
            self.score, self.mood = last.score, mood_for_score(last.score)
            better = FACES.index(self.mood) < was
            self.last_ok = (last.score, now)
            if not self.link.fake:
                self.hist.add(last.score, save=False)
                self.state_due = True            # saved by log_tick when the screen is dark: two flash writes took 16 s (3 Nov 2026)
            wait = max(last.ttl or POLL_IDLE, POLL_IDLE)
        elif last.status == pulse.UNPAIRED:
            wait = POLL_UNPAIRED
        elif last.status == pulse.THROTTLED:
            wait = last.retry_after or POLL_MIN
        elif last.status == pulse.NO_NETWORK:
            wait = self.no_wifi_wait             # away from known Wi-Fi for the day: don't scan every minute
            self.no_wifi_wait = min(self.no_wifi_wait * 2, POLL_NO_WIFI_MAX)
        else:
            wait = POLL_RETRY
        if last.status != pulse.NO_NETWORK:
            self.no_wifi_wait = POLL_NO_WIFI
            self.bag_place = None                # reached a network: the next stretch away starts afresh
        self.next_poll = time.ticks_add(now, int(wait * 1000))
        if self.anim == "sniff":
            self.anim = None
        if was_asked:
            self.sniff_ready = time.ticks_add(now, SNIFF_REST * 1000)
            key = None
            if last.status == pulse.OK and self.out is not None and \
                    self.out.moved_on(walk.ANYWHERE if self.link.fake else self.link.last_place):
                key = walk.pick(last.score)
                self.out.finds.append(key)
            self.walk_own = False
            if last.status == pulse.OK:
                self.fact_after = (last.score, before)
                self.last_verdict = reactions.sniff_verdict(last.score, before)
            else:
                self.last_verdict = None
            if key:
                self.shelf_.add(key)
                self.found(key, walk.found_words(key, last.score), now)
            elif last.status == pulse.OK:
                words, pose, clip = self.last_verdict
                self.say(words, pose, now)
                if clip:
                    self.voice.say(clip)
                if last.score >= ZOOM_SCORE:
                    self.start("zoom", now)      # really clean air: zoomies
                elif last.score < SHAKE_SCORE:
                    self.start("shake", now)     # poor air: it shakes it off
            else:
                self.say("Switch on the phone's hotspot!" if "hotspot" in wifi_note(self.link)
                         else "Can't smell a thing just now.", "look_r", now)
        else:
            self.dirty = True
            if last.status == pulse.OK:
                reactions.on_air_change(None if before is None else last.score - before, last.score, self.voice, better)

    def found(self, key, words, now):
        self.badge = (key, 0)
        self.say(words, "joy" if self.mood in ("thriving", "happy") else "base", now)
        self.start("find", now)
        self.voice.say("jingle", self.voice.CHIRP)
        if not self.awake:
            self.wake(now, "find")             # it found something: show the child

    # ---- once round the loop ----
    def power_tick(self, now):
        """Its battery, read now and then (I2C): the face shows the smoothed level, and the
        log gets a line every few minutes for measuring how long a charge lasts."""
        if time.ticks_diff(now, self.next_battery) >= 0:
            self.next_battery = time.ticks_add(now, BATTERY_EVERY * 1000)
            before = self.battery.shown()
            level, powered, _, _ = read_power()
            self.battery.feed(level, powered)
            if powered != self.console_on:
                self.console_on = powered
                console(powered)
            if self.battery.shown() != before and self.screen == "face":
                self.dirty = True
        if time.ticks_diff(now, self.next_power_log) >= 0:
            self.next_power_log = time.ticks_add(now, POWER_LOG_EVERY * 1000)
            self.power_log.sample(self.doze_summary())
            if not self.awake or self.portal is not None:
                self.flush_due = True            # asleep, or on the static setup screen: a slow write goes unseen

    def tick(self, now, accel):
        self.voice.tick(now)
        self.copy_tick(now)
        self.power_tick(now)
        if self.portal is not None:
            self.setup_tick(now)
            for button, kind in self.buttons.update({"front": _pressed(FRONT), "side": _pressed(SIDE)}, now):
                self.press(button, kind, now)
            if self.dirty:
                self.show(now)
            return
        for button, kind in self.buttons.update({"front": _pressed(FRONT), "side": _pressed(SIDE)}, now):
            self.press(button, kind, now)
        if self.screen == "forget":
            self.forget_tick(now)
        for ev in self.body.update(accel, now):
            self.day.note("feel", "%s %s" % (ev, "awake" if self.awake else "asleep"))
            if self.awake:                      # asleep on a table a "cuddle" is noise, and it made its poll every 15 min (2 Nov 2026)
                self.handled = True
            self.feel(ev, now)
        if self.body.cuddling:
            self.feel("cuddle", now)        # held calmly: start, or go on enjoying it, whenever it's free to
        if LOG_WOBBLE and self.body.wobble is not None and time.ticks_diff(now, self.next_wobble_log) >= 0:
            self.next_wobble_log = time.ticks_add(now, 2000)
            print("stick: wobble %.4f g%s" % (self.body.wobble, ", cuddled" if self.body.cuddling else ""))
        if deviation(accel) > HANDLED_G:
            self.handled = True                # moved, maybe somewhere new: see HANDLED_G
        # out and about: setting off and stopping by itself, its own sniffs, and trotting
        self.motion.feel(self.body.wobble, now, time.ticks_diff)
        moving = self.motion.moving(now, time.ticks_diff)
        busy = self.asked or self.saying or self.tour is not None or self.anim in ("hop", "find")
        if self.out is None:
            if self.motion.set_off(now, time.ticks_diff) and not busy and self.screen != "unpack":
                self.set_off(now)
        else:
            self.out.feel(moving, now, time.ticks_diff)
            if self.motion.stopped(now, time.ticks_diff, outing.WALKIES_HOME_S if self.out.walkies else outing.HOME_S) and not busy:
                self.home(now)
            elif self.out.sniff_due() and not busy and time.ticks_diff(self.sniff_ready, now) <= 0:
                self.asked, self.walk_own = True, True
                self.day.note("sniff", "own")
                self.next_poll = now
            if self.anim in (None, "trot") and self.out is not None and not busy:
                if moving and self.anim is None:
                    self.start("trot", now)
                elif not moving and self.anim == "trot":
                    self.anim, self.dirty = None, True
        # Asleep, that was the look; the housekeeping below runs once a second. 2 Nov 2026: it
        # dozed 93% of the time and still drew a third of awake, because every 60 ms cycle ran
        # all of this at 80 MHz. A button above has already woken it if it needed to.
        if not self.awake and self.portal is None and self.job is None and not self.queue \
                and time.ticks_diff(now, self.last_full) < FULL_TICK_MS:
            return
        self.last_full = now
        # a repeated sniff gives its answer
        if self.asked and self.replay_at is not None and time.ticks_diff(now, self.replay_at) >= 0:
            self.asked, self.replay_at = False, None
            self.anim = None
            words, pose, clip = self.last_verdict
            self.say(words, pose, now)
            if clip:
                self.voice.say(clip)
        # its words fade; now and then a fact follows
        if self.saying and time.ticks_diff(now, self.saying_until) >= 0:
            self.saying, self.badge, self.pose = None, None, "base"
            if self.anim == "find":
                self.anim = None
            self.dirty = True
            if self.fact_after is not None:
                score_now, score_before = self.fact_after
                self.fact_after = None
                day, when = self.local_time()
                key = self.book_.next(score_now, score_before, self.out is not None, when, now, time.ticks_diff, day)
                if key:
                    self.tell(facts.TITLES[key], facts.PAGES[key], now)
        # a fact, a word at a time; a finished page turns itself
        if self.tour is not None:
            t = self.tour
            words = len(t[1][t[2]].split(" "))
            if t[3] < words and time.ticks_diff(now, t[4]) >= 0:
                t[3] += 1
                t[4] = time.ticks_add(now, walk.TOUR_WORD_MS)
                if t[3] >= words:
                    t[5] = time.ticks_add(now, FACT_HOLD * 1000)
                self.dirty = True
            elif t[5] is not None and time.ticks_diff(now, t[5]) >= 0:
                if t[2] + 1 < len(t[1]):
                    t[2], t[3], t[4], t[5] = t[2] + 1, 1, time.ticks_add(now, walk.TOUR_WORD_MS), None
                    self.dirty = True
                else:
                    self.end_tour()
        # flip-books
        if self.anim is not None and time.ticks_diff(now, self.next_frame) >= 0:
            self.frame += 1
            self.next_frame = time.ticks_add(now, FRAME_MS)
            self.dirty = True
            if self.anim == "find" and self.badge is not None:
                self.badge = (self.badge[0], min(self.frame, 2))
            if self.anim == "bow" and self.frame >= 10:
                self.start("hop", now)           # the bow, then up it hops
            elif (self.anim == "hop" and self.frame >= 10) or (self.anim == "cuddle" and time.ticks_diff(now, self.cuddle_until) >= 0) \
                    or (self.anim == "zoom" and self.frame >= 16) or (self.anim == "shake" and self.frame >= 8) \
                    or (self.anim == "tricks" and self.frame >= len(TRICK_FRAMES)) \
                    or (self.anim == "tilt" and (self.copy is None or self.copy["pcm"] is not None)) \
                    or (self.anim == "pop" and self.frame >= 10) \
                    or (self.anim == "wag" and self.frame >= 6) \
                    or (self.anim == "paddle" and time.ticks_diff(now, self.rocking_until) >= 0):
                self.anim = None
        # a little life: a blink, and a wag when it's well
        if self.awake and self.screen == "face" and self.anim is None and not self.saying and self.tour is None:
            if time.ticks_diff(now, self.next_blink) >= 0:
                self.pose, self.next_blink = "blink", time.ticks_add(now, 2800 + jitter(2600))
                self.show(now)
                self.pose = "base"
                self.dirty = True
            elif self.mood in ("thriving", "happy") and self.out is None and time.ticks_diff(now, self.next_wag) >= 0:
                self.next_wag = time.ticks_add(now, 5000 + jitter(6000))
                self.start("wag", now)         # a frame a tick, like every flip-book: six in a row missed button holds
        # the hint swaps every few seconds
        if self.awake and (now // HINT_SWAP_MS) != getattr(self, "_hint_turn", None):
            self._hint_turn = now // HINT_SWAP_MS
            self.dirty = True
        # other screens go back to its face; the screen goes off when nobody's looking
        if self.screen not in ("face", "unpack") and time.ticks_diff(now, self.screen_since) >= BACK_AFTER * 1000:
            self.go("face", now)
        busy = self.asked or self.saying or self.tour is not None or self.anim not in (None, "trot")
        if self.awake and not busy and not self.buttons.busy() and time.ticks_diff(now, self.last_touch) >= OFF_AFTER * 1000:
            self.sleep()
        self.poll_tick(now)
        self.jobs_tick()
        self.radio_tick(now)
        if self.dirty:
            self.show(now)


def watchdog(ms):
    """The chip's watchdog: restarts it if the loop stops feeding it for ms. Asked again, it
    takes the new time (it can't be switched off once on)."""
    try:
        return machine.WDT(timeout=ms)
    except Exception as e:
        print("stick: no watchdog:", e)
        return None


def start_tries(n=None):
    """Failed starts in a row, kept in the RTC's memory: it survives a reset, not a power cut.
    With n, sets it."""
    try:
        rtc = machine.RTC()
        if n is not None:
            rtc.memory(str(n).encode())
            return n
        return int(rtc.memory() or b"0")
    except Exception:
        return 0


def start_failed(e, day):
    """Start-up broke (15 Nov 2026: it stopped after the boot line and sat frozen for ten hours,
    deaf to the buttons). Say what broke in the day log, then restart; after START_TRIES in a row,
    say so on the screen and try again in WDT_PARKED_MS, rather than restart for ever."""
    sys.print_exception(e)
    try:                                         # written at once: this log isn't buffered
        (day or FlashLog(DAY_LOG_PATH, DAY_LOG_MAX)).note("error", "start: %r" % e)
    except Exception:
        pass
    tries = start_tries() + 1
    if tries <= START_TRIES:
        start_tries(tries)
        time.sleep_ms(1000)
        machine.reset()
    start_tries(0)
    watchdog(WDT_PARKED_MS)
    try:
        sf.message("I'm stuck", ["Something broke", "as I woke up.", "I'll try again", "in an hour, or", "switch me off", "and on."])
        backlight(BRIGHT)
    except Exception:
        pass
    while True:
        time.sleep_ms(1000)                      # the watchdog restarts it


def main():
    # Only mpremote's Ctrl-C parks the watchdog; anything else that breaks restarts it
    # (review, 15 Nov 2026: a finally parked it for every error, an hour frozen).
    dog = watchdog(WDT_MS)                       # from the start: a start-up that hangs is caught too
    pet = day = None
    try:
        M5.begin()
        console(read_power()[1])                   # before the first print: on battery the console only costs
        grove_power(False)                         # the battery's biggest drain on the charger: see grove_power
        status_led(STATUS_LED)
        day = FlashLog(DAY_LOG_PATH, DAY_LOG_MAX)
        day.note("boot", why_started())
        PowerLog(POWER_LOG_PATH, POWER_LOG_MAX).note("boot: " + why_started())   # a restart shows in the log too
        print("stick: started:", why_started())
        cfg = load_config()                      # a config.py with a syntax error raises here
        link = pulse.Pulse(cfg["api_base"], cfg["pair_scheme"], token=cfg["token"], home=cfg["home"],
                           transport=pulse.WIFI, apn=None, fake=cfg["fake"])
        pet = Pet(cfg, link)
        link.radio_up()
        sf.begin()
        backlight(BRIGHT)
        sf.face(pet.mood, "base", LABELS[pet.mood], pet.score, hint="Waking up...")
        if setup.asked_again() or not pet.can_poll:
            pet.open_setup()                       # nothing set up, or a failed setup restarted it: its own network and a QR
        elif link.fake:
            print("stick: FAKE_AIR is on - pretend air")
            if cfg["networks"]:
                link.connect_any(cfg["networks"])  # ... still worth knowing the time
        elif not link.connect_any(cfg["networks"]):
            print("stick: no Wi-Fi (%s)" % link.wifi_problem)
        pet.dirty = True
    except KeyboardInterrupt:
        watchdog(WDT_PARKED_MS)                  # a deploy needs the REPL for minutes
        raise
    except Exception as e:
        start_failed(e, day)
    if start_tries():
        start_tries(0)                           # started: the count begins again
    try:
        run_loop(pet, dog)
    except KeyboardInterrupt:
        watchdog(WDT_PARKED_MS)                  # a deploy or a log fetch needs the REPL for minutes
        try:
            pet.flush_logs()                     # keep what is buffered
        except Exception as e:
            print("stick: couldn't flush the logs:", e)
        raise
    except Exception as e:                       # outside the tick's own guard (the logs, M5.update)
        sys.print_exception(e)
        try:
            pet.day.note("error", "loop died: %r" % e)
            pet.day.flush()
        except Exception:
            pass
        machine.reset()


def run_loop(pet, dog):
    while True:
        if dog is not None:
            dog.feed()
        M5.update()
        began = time.ticks_ms()
        try:
            pet.tick(began, read_accel())
            took = time.ticks_diff(time.ticks_ms(), began)
            if took > SLOW_TICK_MS:
                # a slow tick is a button nobody saw: say what it was doing, for `just logs`
                print("stick: slow tick %d ms (screen %s, anim %s, job %s, setup %s)" % (
                    took, pet.screen, pet.anim, pet.job_kind, pet.portal.phase if pet.portal else None))
                pet.day.note("slow", "%d ms screen=%s anim=%s job=%s" % (took, pet.screen, pet.anim, pet.job_kind))
        except Exception as e:
            # A bug must never freeze it (a screen the device couldn't draw did, the first
            # day a child played with it): say what broke, go back to its face, carry on.
            if pet.console_on:
                sys.print_exception(e)
            pet.day.note("error", "loop: %r" % e)
            pet.anim, pet.saying, pet.badge, pet.tour = None, None, None, None
            pet.go("face", time.ticks_ms())
            time.sleep_ms(200)
        pet.log_tick()
        if pet.dozing():
            doze(DOZE_MS)
        else:
            time.sleep_ms(6 if pet.job is not None else 20)


main()
