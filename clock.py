# clock.py — stood on its edge, AirPet is a clock that wears the day's air
#
# Stand it up and, after a moment, the screen becomes a clock: an analogue dial with a
# ring of twelve coloured segments around it, one per hour from now, coloured by the
# hour's forecast Clean Air Score. The hour hand points at "now" on the ring, so the air
# this afternoon is a little way ahead of the hand. Lay it flat and it's itself again.
#
# This module is the clock's rules: which edge it stands on, what the ring shows, what
# it says in the morning. It draws nothing (faces.py) and makes no requests (pulse.py).
import time

STAND_G      = 0.75       # gravity along a screen axis this strong = stood on that edge
FLAT_G       = 0.75       # gravity out of the screen this strong = lying flat
STAND_MS     = 1500       # upright this long before the clock appears (a wobble isn't a stand)
FLAT_MS      = 800        # ... and flat this long before it comes back
FORECAST_FOR = 6 * 60 * 60   # seconds a forecast is trusted before it's fetched again
TOMORROW_FROM = 12        # from this hour the ring needs tomorrow's forecast too
NIGHT_FROM, NIGHT_TO = 21, 7   # the clock dims and it sleeps between these hours
MORNING_AT   = 7          # when it says its line about the day
MORNING_FOR  = 20 * 60    # ... and how long it stays up (seconds)
DIM_AFTER    = 60         # on battery: dim after this many seconds stood up
OFF_AFTER    = 10 * 60    # ... and switch the screen off after this many

# Which way is down, as (axis, sign) of the accelerometer. The rotation each edge needs
# is a table in pompom.py (EDGE_ROTATION): the IMU's axes relative to the screen are a
# thing to confirm on the device, not to guess here.
def edge(accel):
    """Which edge it's standing on: ("x", +1/-1) or ("y", +1/-1); None when flat or
    somewhere in between."""
    ax, ay, az = accel
    if abs(az) >= FLAT_G:
        return None
    if abs(ax) >= STAND_G and abs(ax) >= abs(ay):
        return ("x", 1 if ax > 0 else -1)
    if abs(ay) >= STAND_G:
        return ("y", 1 if ay > 0 else -1)
    return None


class Stance:
    """Watches the accelerometer and says, steadily, whether it's stood up and on which
    edge. Flickers are ignored: a reading has to hold for STAND_MS (or FLAT_MS) first."""
    def __init__(self):
        self.edge = None              # the edge it's settled on, or None = flat
        self._seen = None
        self._since = None

    def update(self, accel, now, ticks_diff):
        """Feed every reading. Returns True when its stance has just changed."""
        seen = edge(accel)
        if seen != self._seen:
            self._seen, self._since = seen, now
            return False
        hold = STAND_MS if seen is not None else FLAT_MS
        if seen != self.edge and ticks_diff(now, self._since) >= hold:
            self.edge = seen
            return True
        return False

    @property
    def upright(self):
        return self.edge is not None


# MicroPython's clock may count from 2000, the forecast's timestamps from 1970.
EPOCH_OFFSET = 946684800 if time.gmtime(0)[0] == 2000 else 0

def to_device(unix):
    return int(unix) - EPOCH_OFFSET

def to_unix(device):
    return int(device) + EPOCH_OFFSET


class Forecast:
    """Hourly Clean Air Scores at home, by hour (device time, start of the hour)."""
    def __init__(self):
        self.hours = {}               # hour start -> score (0..100) or None
        self.place = None             # the place name the forecast came back with
        self.fetched = None           # device time of the last successful fetch
        self.days = set()             # the local dates fetched ("YYYY-MM-DD")

    def add(self, timestamps, scores, place=None, day=None, now=None):
        """A forecast response: parallel lists of unix timestamps and scores."""
        for ts, score in zip(timestamps or (), scores or ()):
            if ts is None:
                continue
            h = to_device(ts) - to_device(ts) % 3600
            self.hours[h] = None if score is None else max(0, min(100, int(round(score))))
        if place:
            self.place = place
        if day:
            self.days.add(day)
        self.fetched = now if now is not None else time.time()
        # forget hours more than a day old, so the dict never grows
        if self.fetched is not None:
            for h in [h for h in self.hours if h < self.fetched - 24 * 3600]:
                del self.hours[h]

    def ring(self, now):
        """Twelve scores for the ring: this hour, then the eleven after it. None where
        the forecast has nothing."""
        start = now - now % 3600
        return [self.hours.get(start + i * 3600) for i in range(12)]

    def stale(self, now):
        return self.fetched is None or now - self.fetched >= FORECAST_FOR

    def wants(self, now, local_hour, today, tomorrow):
        """Which local dates to fetch now: today if the forecast is stale or missing,
        plus tomorrow once the ring reaches into it."""
        want = []
        if self.stale(now) or today not in self.days:
            want.append(today)
        if local_hour >= TOMORROW_FROM and (self.stale(now) or tomorrow not in self.days):
            want.append(tomorrow)
        if self.stale(now):
            self.days = set()
        return want


def is_night(hour):
    return hour >= NIGHT_FROM or hour < NIGHT_TO

def morning_line(morning, afternoon):
    """What it says at breakfast, from the morning's and the afternoon's scores (the
    worst hour of each, or None). About the day, with somewhere nicer to try: never
    a warning for its own sake."""
    if morning is None:
        return "Morning! I'll sniff out the day soon."
    if morning >= 60 and (afternoon is None or afternoon >= 60):
        return "Lovely air today. Walk to school?"
    if morning >= 60:
        return "Fresh now, stuffy later. Park later?"
    if afternoon is not None and afternoon >= 60:
        return "Stuffy now, better later. Quiet streets!"
    return "Stuffy today. Let's take the quiet way."

def summary(ring):
    """(worst of the next few hours, worst of the afternoon) from a ring that starts now:
    the morning line's two ingredients. The 'afternoon' is hours 6 to 11 ahead."""
    def worst(scores):
        scores = [s for s in scores if s is not None]
        return min(scores) if scores else None
    return worst(ring[:4]), worst(ring[6:12])
