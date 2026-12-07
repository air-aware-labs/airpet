# stick_input.py — what the StickS3 feels, turned into events. No touchscreen: two buttons
# and the accelerometer. Draws nothing, and is tested without a device.
#
#   Buttons: ("front" | "side", "press" | "hold"). A press is a click; keeping a button
#            down for HOLD_MS is a hold, which fires as soon as it counts (not on release),
#            so a child sees walkies start while their thumb is still on it. Both held
#            together for BOTH_MS is ("both", "hold"), and neither then counts alone.
#   Body:    "cuddle" (held calmly in a hand for a moment: eyes shut, hearts) and "rock"
#            (rocked gently side to side: it paddles). Both reward gentleness: a knock or
#            a bang does nothing at all (a tap was tried, 15 Oct 2026, and would have
#            taught children to bang it on the table). Tune the numbers below.

import time            # at the top: an import inside _diff cost 240 ms a call at 80 MHz (2 Nov 2026)

HOLD_MS = 700
BOTH_MS = 10000        # both buttons down this long: "start fresh?" (a grown-up's reset, 15 Nov 2026)

CUDDLE_MIN = 0.004     # how much it wobbles (the spread of the readings): a hand never gets below
                       # this; on a table it does
CUDDLE_MAX = 0.06      # ... and above this it's being moved about, not held
CUDDLE_MS = 2000       # held like that this long is a cuddle
WOBBLE_N = 20          # readings the wobble is worked out over (about half a second)
ROCK_AXES = (0, 1)     # both axes in the screen's plane: which is "across" depends on how it's held
ROCK_G = 0.35          # tilted this far one way, then the other, is a swing
ROCK_SWINGS = 3        # this many swings ...
ROCK_WINDOW_MS = 2500  # ... inside this window is rocking


def _diff(a, b):
    try:
        return time.ticks_diff(a, b)
    except AttributeError:
        return a - b


class Buttons:
    def __init__(self):
        self._down = {}            # name -> when it went down
        self._held = set()         # names whose hold has already fired
        self._both = None          # when both went down; None while they aren't
        self._chorded = set()      # names in a both-buttons hold: silent until let go

    def update(self, states, now):
        """states: {"front": bool, "side": bool}. Returns [(name, "press" | "hold")], and
        ("both", "hold") once both have been down together for BOTH_MS."""
        events = []
        for name, down in states.items():
            since = self._down.get(name)
            if down and since is None:
                self._down[name] = now
            elif down and name not in self._held and name not in self._chorded and _diff(now, since) >= HOLD_MS:
                self._held.add(name)
                events.append((name, "hold"))
            elif not down and since is not None:
                if name not in self._held and name not in self._chorded:
                    events.append((name, "press"))
                del self._down[name]
                self._held.discard(name)
                self._chorded.discard(name)
        if len(self._down) >= 2:
            if self._both is None:
                self._both = now
                self._chorded.update(self._down)   # neither counts on its own any more
            elif self._both is not False and _diff(now, self._both) >= BOTH_MS:
                self._both = False                 # fired: not again until both are let go
                events.append(("both", "hold"))
        else:
            self._both = None
        return events

    def held_for(self, name, now):
        """How long this button has been down on its own, in ms (None when it isn't, or it's
        still part of a both-buttons hold)."""
        since = self._down.get(name)
        return None if since is None or name in self._chorded else _diff(now, since)

    def busy(self):
        return bool(self._down)


class Body:
    def __init__(self):
        self._mags = []                # the last WOBBLE_N readings' size, in g
        self.wobble = None             # their spread, for tuning (stick.py logs it)
        self._held_since = None
        self.cuddling = False
        self._side = {}
        self._swings = []

    def update(self, accel, now):
        events = []
        ax, ay, az = accel
        self._mags.append((ax * ax + ay * ay + az * az) ** 0.5)
        if len(self._mags) > WOBBLE_N:
            self._mags.pop(0)
        # a cuddle: wobbling the way a hand holds something, not still as a table and not
        # being moved, for a couple of seconds
        if len(self._mags) == WOBBLE_N:
            mean = sum(self._mags) / WOBBLE_N
            self.wobble = (sum((m - mean) ** 2 for m in self._mags) / WOBBLE_N) ** 0.5
            if CUDDLE_MIN <= self.wobble <= CUDDLE_MAX:
                if self._held_since is None:
                    self._held_since = now
                if not self.cuddling and _diff(now, self._held_since) >= CUDDLE_MS:
                    self.cuddling = True
                    events.append("cuddle")
            else:
                self._held_since, self.cuddling = None, False
        # rocking: tilted past ROCK_G one way, then the other, again and again, on either
        # axis across the screen (held upright or flat, the other axis stays one side)
        swung = False
        for axis in ROCK_AXES:
            a = accel[axis]
            side = 1 if a > ROCK_G else -1 if a < -ROCK_G else 0
            was = self._side.get(axis, 0)
            if side and side != was:
                if was:
                    swung = True
                self._side[axis] = side
        if swung:
            self._swings.append(now)
        self._swings = [t for t in self._swings if _diff(now, t) <= ROCK_WINDOW_MS]
        if swung and len(self._swings) >= ROCK_SWINGS:
            events.append("rock")
        return events
