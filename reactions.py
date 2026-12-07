# reactions.py — AirPet's senses, its voice, and its little performances.
#
# The seconds loop: a child pats it, shakes it, tilts it, hides its eyes — and it
# answers straight away. This is what makes it feel alive between polls. Senses turns
# raw touch / accelerometer / proximity readings into events; Voice makes the small
# noises (gentle, rare, one long press to mute); the performances at the bottom are
# flip-book animations over whole frames that faces.py composes off-screen.

import json
import struct
import time

import M5

# ---- tunables ----
MULTI_TAP_MS      = 420      # a tap waits this long for another: 3 in a row = "triple" (details).
                             # People triple-tap with gaps of up to ~350 ms; 260 was too tight and
                             # every tap became its own pat. The wait isn't felt, because "tapped"
                             # fires the instant the finger lifts and the yip plays on that.
HOLD_MS           = 900      # touch held this long = "hold" (cycle mood, a demo override)
LONG_MS           = 3000     # ... this long = "longhold" (unused: mute moved to the details screen,
                             # because a child gripping it could mute it by accident)
SHAKE_G           = 0.6      # accel deviation (g) that counts as one shake hit
SHAKE_HITS        = 3        # hits within SHAKE_WINDOW_MS = a shake
SHAKE_WINDOW_MS   = 800
SHAKE_COOLDOWN_MS = 1500     # one shake performance at a time
TILT_G            = 0.45     # sideways g to start "looking" that way
TILT_RELEASE_G    = 0.25     # ... and to stop; the gap stops flicker at the threshold
TILT_AXIS         = 0        # which accel axis is screen-left/right; flip TILT_SIGN if it looks the wrong way
TILT_SIGN         = 1
SWIPE_PX          = 45       # a touch that travels this far sideways is a swipe, not a tap
STROKE_PX         = 55       # every this-much a finger travels while down is one "stroke" (petting)
STILL_PX          = 16       # a finger that has moved further than this isn't "holding"
PROX_COVER        = 600      # LTR553 proximity counts (0-2047) that mean a hand over it
PROX_CLEAR        = 300
COVER_MS          = 400      # hand must stay that long — a passing wave isn't peekaboo
VOLUME            = 96       # speaker volume 0-255; it's a companion, not an alarm
PREFS_PATH        = "/flash/pompom_prefs.json"
SOUNDS_DIR        = "/flash/sounds"


class Senses:
    """Feed it one reading per loop tick; it returns the events that happened."""

    def __init__(self):
        self._down = None        # ticks when the touch began
        self._held = 0           # 0 = not yet a hold, 1 = hold fired, 2 = longhold fired
        self._taps = 0           # quick taps so far in this burst
        self._tap_at = 0         # ticks of the last one's release
        self._from = None        # where the touch began, and where it was last seen
        self._at = None
        self.tap_pos = None      # where the most recent tap landed (x, y), for on-screen buttons
        self._travel = 0         # how far the finger has moved in this touch, all directions
        self._stroke_at = 0      # the travel at which the last stroke was counted
        self._stroked = False
        self._hits = []          # recent shake hits (ticks)
        self._last_hit = -10000
        self._shake_at = -10000
        self._tilt = 0
        self._cover_since = None
        self._covered = False

    def _swipe(self):
        if self._from is None or self._at is None or self._held:
            return None
        dx, dy = self._at[0] - self._from[0], self._at[1] - self._from[1]
        if abs(dx) >= SWIPE_PX and abs(dx) > 1.5 * abs(dy):
            return "swipe_left" if dx < 0 else "swipe_right"
        return None

    def busy(self):
        """A finger is down or a tap burst is still being counted: don't start anything
        that would stop the loop looking (an idle blink would swallow the next tap)."""
        return self._down is not None or self._taps > 0

    def update(self, touching, accel, prox, now, pos=None):
        events = []
        # -- touch: taps are counted on release and resolved once the burst is over (three
        #    quick ones = "triple", otherwise one "tap"); hold / longhold fire while down --
        if touching:
            if self._down is None:
                if self._taps and time.ticks_diff(now, self._tap_at) > MULTI_TAP_MS:
                    self._taps = 0            # the earlier burst was over: it was a tap
                    events.append("tap")
                self._down = now
                self._held = 0
                self._from = self._at = pos
                self._travel = self._stroke_at = 0
                self._stroked = False
            else:
                if pos is not None:
                    if self._at is not None:
                        self._travel += abs(pos[0] - self._at[0]) + abs(pos[1] - self._at[1])
                    self._at = pos
                    if self._from is None:
                        self._from = pos
                    if self._travel - self._stroke_at >= STROKE_PX:
                        # petting: reported while the finger is still moving, as often
                        # as it keeps going, so it can respond to every stroke
                        self._stroke_at = self._travel
                        self._stroked = True
                        events.append("stroke")
                held = time.ticks_diff(now, self._down)
                if self._travel > STILL_PX:
                    pass                      # a moving finger is stroking, not holding
                elif held >= LONG_MS and self._held < 2:
                    self._held = 2
                    self._taps = 0
                    events.append("longhold")
                elif held >= HOLD_MS and self._held < 1:
                    self._held = 1
                    self._taps = 0
                    events.append("hold")
        else:
            if self._down is not None:
                swipe = self._swipe()
                if swipe:
                    self._taps = 0            # a swipe is not a tap, and ends any burst
                    events.append(swipe)
                elif self._stroked:
                    self._taps = 0            # nor is a stroke
                elif self._held == 0:
                    self.tap_pos = self._at or self._from
                    self._taps += 1
                    self._tap_at = now
                    if self._taps == 1:
                        events.append("tapped")   # instant feedback; "tap" or "triple" follows
                self._down = None
            if self._taps >= 3:
                self._taps = 0
                events.append("triple")
            elif self._taps and time.ticks_diff(now, self._tap_at) > MULTI_TAP_MS:
                self._taps = 0
                events.append("tap")
        # -- shake: several sharp jolts close together --
        ax, ay, az = accel
        dev = abs((ax * ax + ay * ay + az * az) ** 0.5 - 1.0)
        if dev > SHAKE_G and time.ticks_diff(now, self._last_hit) > 80:
            self._hits.append(now)
            self._last_hit = now
        self._hits = [t for t in self._hits if time.ticks_diff(now, t) <= SHAKE_WINDOW_MS]
        if len(self._hits) >= SHAKE_HITS and time.ticks_diff(now, self._shake_at) > SHAKE_COOLDOWN_MS:
            self._shake_at = now
            self._hits = []
            events.append("shake")
        # -- tilt: sustained sideways lean; edge-triggered with hysteresis --
        a = accel[TILT_AXIS] * TILT_SIGN
        if self._tilt == 0 and a > TILT_G:
            self._tilt = 1
            events.append("tilt_right")
        elif self._tilt == 0 and a < -TILT_G:
            self._tilt = -1
            events.append("tilt_left")
        elif self._tilt != 0 and abs(a) < TILT_RELEASE_G:
            self._tilt = 0
            events.append("tilt_none")
        # -- peekaboo: a hand held over the sensor, then taken away --
        if prox is not None:
            if prox > PROX_COVER:
                if self._cover_since is None:
                    self._cover_since = now
                elif not self._covered and time.ticks_diff(now, self._cover_since) >= COVER_MS:
                    self._covered = True
                    events.append("cover")
            elif prox < PROX_CLEAR:
                if self._covered:
                    events.append("uncover")
                self._covered = False
                self._cover_since = None
        return events


FADE_IN_MS  = 4       # ramps at each end of a clip, so one that starts or stops mid-wave
FADE_OUT_MS = 25      # doesn't click
TAIL_MS     = 30      # silence appended, so the speaker settles at zero before it idles

def load_clip(path):
    """Read a mono 16-bit PCM WAV into memory, ready for M5.Speaker.playRaw.

    Why not M5.Speaker.playWavFile: it streams the file through three 512-byte buffers
    on its own stack and returns while the last two are still queued, so the end of
    every clip is played from memory that's already been reused — an audible click.
    Loading the samples and holding on to them avoids that. Returns (pcm, rate).
    """
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise ValueError("not a WAV file")
    rate, pcm, i = 16000, None, 12
    while i + 8 <= len(raw):                       # walk the chunks: afconvert adds a filler one
        cid = raw[i:i + 4]
        size = struct.unpack_from("<I", raw, i + 4)[0]
        if cid == b"fmt ":
            fmt, chans, rate = struct.unpack_from("<HHI", raw, i + 8)
            bits = struct.unpack_from("<H", raw, i + 22)[0]
            if fmt != 1 or chans != 1 or bits != 16:
                raise ValueError("need mono 16-bit PCM")
        elif cid == b"data":
            pcm = bytearray(raw[i + 8:i + 8 + size])
            break
        i += 8 + size + (size & 1)
    if pcm is None:
        raise ValueError("no audio data")
    n = len(pcm) // 2
    for count, from_end in ((min(n // 2, rate * FADE_IN_MS // 1000), False),
                            (min(n // 2, rate * FADE_OUT_MS // 1000), True)):
        for k in range(count):
            at = 2 * (n - 1 - k if from_end else k)
            struct.pack_into("<h", pcm, at, struct.unpack_from("<h", pcm, at)[0] * k // count)
    pcm.extend(bytes(2 * (rate * TAIL_MS // 1000)))
    return pcm, rate


class Voice:
    # (frequency Hz, ms); None = a rest
    CHIRP = ((1319, 70), (1760, 120))                       # happy: a bright two-note
    HUM   = ((440, 140), (494, 180))                        # content
    TRILL = ((330, 40), (440, 40)) * 4                      # shaking the fur out
    BOO   = ((880, 60), (1175, 60), (1568, 150))            # peekaboo!
    SIGH  = ((392, 180), (330, 260))                        # not feeling great
    COUGH = ((196, 60), (None, 50), (185, 90))              # entering bad air

    def __init__(self):
        self.muted = False
        self._clips = {}                 # path -> (pcm bytearray, sample rate), held for good
        try:
            with open(PREFS_PATH) as f:
                self.muted = bool(json.load(f).get("muted", False))
        except (OSError, ValueError, AttributeError):
            pass
        try:
            M5.Speaker.setVolume(VOLUME)
        except Exception:
            pass

    def toggle_mute(self):
        self.muted = not self.muted
        try:
            with open(PREFS_PATH, "w") as f:
                json.dump({"muted": self.muted}, f)
        except OSError:
            pass
        return self.muted

    def sample(self, name):
        """Play /flash/sounds/<name>.wav. Returns False if muted or missing, so a caller
        can fall back to a tone phrase. Doesn't block: the clip plays while it animates."""
        if self.muted:
            return False
        return self.play_file("%s/%s.wav" % (SOUNDS_DIR, name))

    def play_file(self, path):
        # Clips are loaded once and KEPT: the speaker plays straight from this memory,
        # so the buffer has to outlive the sound. (That is exactly what the firmware's
        # own playWavFile gets wrong — see load_clip.)
        clip = self._clips.get(path)
        if clip is None:
            try:
                clip = load_clip(path)
            except Exception as e:
                print("voice: can't load", path, e)
                return False
            self._clips[path] = clip
        pcm, rate = clip
        try:
            M5.Speaker.playRaw(pcm, rate, False, 1, 0, True)
            return True
        except Exception as e:
            print("voice: can't play", path, e)
            return False

    def say(self, name, tones=None):
        """Its real voice if the clip is on the device, the tone phrase if not."""
        if not self.sample(name) and tones:
            self.play(tones)

    def play(self, notes):
        if self.muted:
            return
        for freq, ms in notes:
            if freq:
                try:
                    M5.Speaker.tone(freq, ms)
                except Exception:
                    return
            time.sleep_ms(ms + 15)


# ---- performances ----
# Each takes `draw`, a callable that redraws AirPet as it is now in a named pose
# (see faces.draw_face) and pushes the whole frame at once. A performance is a flip-book:
# one pose after another. A frame takes about 85 ms to compose, so most need no sleeps.
def _unwell(mood):
    return mood in ("panting", "yucky")

def pat_sound(mood, voice):
    # The voice of a pat, on its own, so it can answer the moment the finger lifts
    # while the animation waits to see whether this is the first of three taps.
    if mood == "panting":
        voice.say("pant", voice.SIGH)
    elif mood == "yucky":
        voice.say("yawn", voice.SIGH)
    else:
        voice.say("bark", voice.CHIRP)

def pat(draw, mood, voice, sound=True):
    # A stroke on the glass. Well: a yip, eyes squeezed shut with joy, the tail wags,
    # hearts float up and fade. Unwell: it tries, bless it — a slow wag (or a small
    # smile if it's lying down), the hearts, and it pants or gives a sleepy sigh.
    # Never nothing: a pat always lands.
    if sound:
        pat_sound(mood, voice)
    if _unwell(mood):
        for i in range(14):
            draw("wag_up" if mood == "panting" and i % 6 < 3 else ("joy" if mood == "yucky" else "base"), hearts=i / 13)
        draw()
        return
    for i in range(14):
        draw("joy_up" if i % 2 == 0 else "joy_dn", hearts=i / 16)
    for i in range(14, 17):
        draw("joy", hearts=i / 16)
    draw()

def shake(draw, mood, voice):
    # Shaking the fur out: ears and tail flap, then wide eyes and a woof ("what was THAT")
    for i in range(6):
        draw("shake_a" if i % 2 == 0 else "shake_b")
    draw("wide")
    voice.say("woof", voice.TRILL)
    time.sleep_ms(600)
    draw()

def look(draw, direction):
    # tilt it and its eyes roll to the low side
    draw("look_l" if direction < 0 else "look_r")

def look_back(draw):
    draw()

def hide(draw):
    draw("closed")

def peekaboo(draw, voice):
    draw("wide")
    voice.say("chirp", voice.BOO)
    time.sleep_ms(500)
    draw()

def sniff(draw, voice):
    # Somewhere new: nose up, ears up, a sniff. Held while the poll finds out what the
    # air is like here, so the answer lands as its reaction to the place.
    draw("sniff")
    voice.say("sniff")

def sniffing(draw, tick):
    # While the answer is on its way it never stops: sniff-sniff, pause, sniff-sniff,
    # pause. Its nose scrunches and its muzzle creases on each sniff. Chosen from four
    # prototypes on the design page; a constant motion says "I'm working on it".
    draw("sniff_in" if tick % 6 in (0, 2) else "sniff")

def sniff_verdict(score, before=None):
    """What it makes of the air RIGHT HERE: (words, pose, clip, fallback tones name).
    This is about the place, not about it or the child: never 'you took me somewhere
    bad', always what the air is like and, if it's poor, somewhere nicer to try."""
    if score >= 80:
        words, pose, clip = "Ooh, lovely fresh air!", "joy", "whine"
    elif score >= 60:
        words, pose, clip = "Mmm, smells good here.", "joy", "bark"
    elif score >= 40:
        words, pose, clip = "Hmm. A bit stuffy.", "look_l", None
    elif score >= 20:
        words, pose, clip = "Achoo! Whiffy here.", "closed", "sneeze"
    else:
        words, pose, clip = "Cough! Let's find a park.", "closed", "cough"
    if before is not None:                      # compared with the last sniff, if it changed
        if score - before >= 10:
            words = "Better than before!" if score < 80 else "Ooh, much fresher!"
        elif before - score >= 10 and score >= 40:
            words = "Not as nice as before."
        elif abs(score - before) <= 2 and 40 <= score < 80:
            words = "Same as before. " + ("Nice." if score >= 60 else "Hmm.")
    return words, pose, clip

# ---- a word about the air, unprompted (6 Nov 2026, a young tester) ----
# Now and then, as it wakes, it says something about the air from its last reading: no
# new sniff, no credit. About the place, never the child, and poor air comes with somewhere
# nicer to try, like the sniff verdict. Each fits its bubble (three lines of 13).
REMARKS = (
    (80, "joy", ("Lovely clean air today!", "The air's super fresh!", "Perfect air for a walk!")),
    (60, "joy", ("The air's nice and fresh.", "Good air today.", "Mmm, nice air today.")),
    (40, "look_l", ("The air's a bit stuffy.", "Air's okay. Parks are fresher.")),
    (20, "closed", ("Whiffy air. Back streets are cleaner.", "Not great air. A park?")),
    (0, "closed", ("Poor air now. Somewhere green?", "Yuck, poor air. Let's find a park.")),
)
STALE_H = 3                   # a reading this old: ask for a sniff instead
CHANGE_WORDS = ("The air's got better!", "The air was fresher earlier.")

def air_remark(score, before=None, hours_old=0, pick=None):
    """(words, pose) for its last reading, or None with no reading. before is the reading
    before it: a real change gets said; pick(n) chooses among n lines (default the first)."""
    if score is None:
        return None
    if hours_old >= STALE_H:
        return "Time for a sniff? Press me!", "look_l"
    if before is not None and score - before >= 10:
        return CHANGE_WORDS[0], "joy"
    if before is not None and before - score >= 10 and score < 80:
        return CHANGE_WORDS[1], "look_l"
    for floor, pose, lines in REMARKS:
        if score >= floor:
            return lines[pick(len(lines)) if pick else 0], pose
    return None

def no_smell(draw):
    draw("look_r", speech="Can't smell a thing just now.")

# ---- going for a walk ----
TROT = ("trot_0", "trot_1", "trot_2", "trot_1")     # left paw, both down, right paw, both down

def walkies(draw, mood, voice):
    # The child tapped the paw: it's up and hopping, lead on, before they set off.
    voice.say("bark" if not _unwell(mood) else "whine", voice.CHIRP)
    for i in range(8):
        draw("hop_up" if i % 2 else "hop_dn", speech="Walkies!")
    draw()

def trotting(draw, mood, tick):
    # While the child walks, it trots. Unwell, it plods: the same steps at half the pace.
    draw(TROT[(tick if not _unwell(mood) else tick // 2) % 4])

def found(draw, key, words, voice, well):
    # It's sniffed something out: the bubble pops open, and there it is.
    for stage in (0, 1, 2):
        draw("joy" if well else "base", speech=words, badge=(key, stage))
    voice.say("jingle", voice.CHIRP)

def petting(draw, mood, tick):
    # Being stroked: eyes squeezed shut, hearts streaming up for as long as it goes on, a
    # wagging tail if it's well, and it paddles: one front paw lifts, then the other. The
    # paws are what tell a stroke from a pat. tick counts frames since the petting began.
    hearts = (tick % 14) / 14
    pose = PADDLE[tick % len(PADDLE)]
    if not _unwell(mood):                   # unwell, it hasn't the energy to wag, but it loves it
        pose += "_up" if tick % 2 == 0 else "_dn"
    draw(pose, hearts=hearts)

PADDLE = ("paw_l", "paw_l", "joy", "paw_r", "paw_r", "joy")   # left up, down, right up, down

def pet_sound(mood, voice):
    # one happy noise as the petting starts; not one per stroke
    if mood == "panting":
        voice.say("pant", voice.SIGH)
    elif mood == "yucky":
        voice.say("yawn", voice.SIGH)
    else:
        voice.say("whine", voice.HUM)

# Idle life is played one frame per tick, never as a block: a child's tap lasts a tenth
# of a second, and a half-second wag that nothing can interrupt swallows it whole. Each of
# these is a generator; the main loop draws a frame, looks for touches, draws the next,
# and drops the animation the moment it's touched.
def blink_frames(draw):
    draw("blink")       # a frame is ~90 ms, which is a blink
    yield
    draw()

def idle_wag_frames(draw):
    for i in range(6):
        draw("wag_up" if i % 2 == 0 else "wag_dn")
        yield
    draw()

def on_air_change(delta, score, voice, better_mood=False):
    # The walk's payoff, in voice. delta is this reading minus the last one (None if there
    # wasn't one). Only on a real change, never a running commentary.
    #   feeling better (up a mood band)      -> the sparkly jingle
    #   stepped into much worse air          -> a cough if it's poor, a sneeze if merely worse
    #   reached much cleaner air             -> a happy whine
    if better_mood:
        voice.say("jingle", voice.CHIRP)
    elif delta is None:
        return
    elif delta <= -25:
        if score < 40:
            voice.say("cough", voice.COUGH)
        else:
            voice.say("sneeze")
    elif delta >= 25 and score >= 60:
        voice.say("whine", voice.CHIRP)
