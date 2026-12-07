# walk.py — going for a walk, and what it brings back
#
# The child taps the paw and they set off. While the child walks it trots; every few
# minutes of walking it stops to sniff (one credit each, capped per walk), and if they
# have moved on since the last sniff it finds something. Cleaner air means nicer finds,
# and the rarest only turn up in the cleanest air: the reward is for the choice the child
# can make, which is walking somewhere cleaner. Poor air never takes anything away.
#
# This module is the walk's rules and its shelf of finds. It draws nothing and touches no
# hardware beyond the shelf's file, so all of it runs under the tests.
import json
import os

SHELF_PATH   = "/flash/pompom_finds.json"
SNIFF_EVERY  = 3 * 60     # seconds of actual walking between the sniffs it takes itself
MAX_SNIFFS   = 10         # ... and how many of those a walk gets: each costs a credit
HOME_AFTER   = 5 * 60     # stood still this long, it takes itself home
STEP_G       = 0.18       # a jolt this far from 1 g is a footfall
STEP_GAP_MS  = 280        # footfalls come no faster than this; anything quicker is one step
MOVING_MS    = 2500       # two steps inside this window and it's "walking"
STEPS_MOVED  = 80         # with no Wi-Fi to go by, this many steps since the last find counts as somewhere new
SAME_PLACE   = 0.5        # share of Wi-Fi networks still in view above which it's the same place

ANYWHERE = "anywhere"     # a place that always counts as new (pretend air has no Wi-Fi scan)

# (key, name, tier). Tier 0 turns up in any air, tier 1 needs good air (60 and up),
# tier 2 only the cleanest (80 and up). The order is the shelf's: four to a row, so each
# row is a tier.
FINDS = (
    ("pebble", "pebble", 0), ("stick", "stick", 0), ("leaf", "leaf", 0), ("acorn", "acorn", 0),
    ("daisy", "daisy", 1), ("feather", "feather", 1), ("pinecone", "pine cone", 1), ("conker", "conker", 1),
    ("butterfly", "butterfly", 2), ("clover", "four-leaf clover", 2), ("shell", "shiny shell", 2), ("ladybird", "ladybird", 2),
)
ORDER = tuple(f[0] for f in FINDS)
NAMES = {f[0]: f[1] for f in FINDS}
TIERS = {f[0]: f[2] for f in FINDS}

# The first time the child starts a walk it explains it, a page at a time, each word
# appearing in turn so a new reader can follow. Short words, its voice, nothing about credits.
TOUR = (
    "Walkies! While you walk, I trot along and sniff the air every few minutes.",
    "When we get somewhere new, I might find a treasure. Fresh air has the best ones!",
    "Tap the little house when it's time to go home.",
)
TOUR_WORD_MS = 260        # one word at a time, at about reading-aloud pace

def best_tier(score):
    return 2 if score >= 80 else 1 if score >= 60 else 0

def pick(score, rand=None):
    """What it finds in air this good. Better air widens the choice; it never narrows it,
    so a clean-air walk still turns up the odd stick. rand is a function returning 0..1."""
    r = rand() if rand else _rand()
    top = best_tier(score)
    if top == 2:
        tier = 2 if r < 0.4 else 1 if r < 0.75 else 0
    elif top == 1:
        tier = 1 if r < 0.6 else 0
    else:
        tier = 0
    choices = [k for k in ORDER if TIERS[k] == tier]
    r2 = rand() if rand else _rand()
    return choices[min(len(choices) - 1, int(r2 * len(choices)))]

def _rand():
    return (os.urandom(1)[0] * 256 + os.urandom(1)[0]) / 65536

def found_words(key, score):
    """What it says as it holds it up. In poor air the find is still a find, and it
    suggests somewhere nicer: about the place, never about the child."""
    name = NAMES[key]
    article = "An" if name[0] in "aeiou" else "A"
    if score < 40:
        return "%s %s! Smelly here, let's go." % (article, name)
    return "%s %s!" % (article, name)

def same_place(a, b):
    """Two Wi-Fi fingerprints (sets of hashed network ids): is this the same spot?"""
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= SAME_PLACE


class Shelf:
    """Everything it has ever found: a count of each. Counts only; never where or when."""
    def __init__(self, path=None, save=True):
        self.path = path = path or SHELF_PATH
        self.saving = save            # pretend air's finds are never written down
        self.counts = {}
        if save:
            try:
                with open(path) as f:
                    data = json.load(f)
                self.counts = {k: int(n) for k, n in data.items() if k in NAMES and int(n) > 0}
            except (OSError, ValueError, TypeError, AttributeError):
                self.counts = {}

    def add(self, key):
        self.counts[key] = self.counts.get(key, 0) + 1
        if self.saving:
            try:
                with open(self.path, "w") as f:
                    json.dump(self.counts, f)
            except OSError as e:
                print("walk: couldn't save the shelf:", e)
        return self.counts[key]

    def kinds(self):
        return len(self.counts)


class Walk:
    """One walk, from the paw button to home."""
    def __init__(self, now, place=None):
        self.started = now
        self.steps = 0
        self.best = None              # the best air it sniffed on this walk
        self.finds = []               # in the order it found them
        self.sniffs = 0               # the ones it took itself (the child's are free of the cap)
        self.place = place            # where it last sniffed: a Wi-Fi fingerprint, or None
        self.steps_at_find = 0
        self._walked_ms = 0           # walking time since its last sniff
        self._last_feel = now
        self._last_step = None
        self._step_before = None
        self._above = False
        self._still_since = now

    def feel(self, dev, now, ticks_diff):
        """Feed it the accelerometer (dev = how far from 1 g) every tick. Counts
        footfalls and keeps the walking clock."""
        if dev >= STEP_G:
            if not self._above and (self._last_step is None or ticks_diff(now, self._last_step) >= STEP_GAP_MS):
                self._step_before, self._last_step = self._last_step, now
                self.steps += 1
            self._above = True
        else:
            self._above = False
        dt = ticks_diff(now, self._last_feel)
        self._last_feel = now
        if self.moving(now, ticks_diff):
            self._walked_ms += min(dt, 1000)      # a long animation isn't a long walk
            self._still_since = now

    def moving(self, now, ticks_diff):
        return (self._step_before is not None and ticks_diff(now, self._step_before) <= MOVING_MS)

    def sniff_due(self):
        return self.sniffs < MAX_SNIFFS and self._walked_ms >= SNIFF_EVERY * 1000

    def began_sniff(self, own):
        """A sniff is on its way: one it took itself (own) or one the child asked for."""
        self._walked_ms = 0
        if own:
            self.sniffs += 1

    def over(self, now, ticks_diff):
        """Time to go home: it has had all its sniffs, or they've stood still too long."""
        return self.sniffs >= MAX_SNIFFS or ticks_diff(now, self._still_since) >= HOME_AFTER * 1000

    def sniffed(self, score, place, rand=None):
        """The air here is `score`. Returns what it found, or None if they haven't moved
        on since the last sniff. place is this spot's Wi-Fi fingerprint (None if there was
        no Wi-Fi to see, ANYWHERE if it should always count as new)."""
        if self.best is None or score > self.best:
            self.best = score
        if place == ANYWHERE:
            moved = True
        elif place and self.place:
            moved = not same_place(place, self.place)
        elif place and self.place is None and not self.finds:
            moved = True                          # the first sniff anywhere: nothing to compare with
        else:
            moved = self.steps - self.steps_at_find >= STEPS_MOVED   # no Wi-Fi: go by its paws
        if place and place != ANYWHERE:
            self.place = place
        if not moved:
            return None
        key = pick(score, rand)
        self.finds.append(key)
        self.steps_at_find = self.steps
        return key

    def summary(self, now, ticks_diff):
        """What the walk came to: (minutes, steps, best air, [(find, how many), ...])."""
        tally = []
        for key in ORDER:
            n = self.finds.count(key)
            if n:
                tally.append((key, n))
        return max(1, ticks_diff(now, self.started) // 60000), self.steps, self.best, tally
