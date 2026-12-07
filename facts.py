# facts.py — what it knows about air pollution, and when it says it
#
# After a sniff it sometimes adds one fact that fits what it just smelt: what air
# pollution is, where it comes from, why clean air matters, and what the child can do
# about it. Each fact the child has heard goes in its book, where they can hear it again.
#
# The wording was reviewed and agreed on 5 Oct 2026, fact by fact, against
# sources (Air Aware Labs' own evidence pages first, then the Chief Medical Officer's
# 2022 report, DEFRA's emissions statistics, Asthma + Lung UK, US EPA, King's College
# London). notes/air-facts-review.html has every quote and link: don't reword a fact
# or add one without checking it the same way. Rules for the voice: "particles", not
# "bits"; never frightening (no deaths, no hospital numbers); about the place and what
# can be done, never blame.
#
# This module draws nothing and touches no hardware beyond the book's file.
import json

BOOK_PATH = "/flash/pompom_facts.json"
GAP_S     = 10 * 60       # at least this long between facts: a fact after every sniff is a lecture
PER_DAY   = 2             # ... and no more than this many in a day, so twelve last a week or so

def _winter_evening(when):
    # when = (month, hour) in UK time, or None if the clock isn't set (then any time will do)
    return when is None or ((when[0] >= 10 or when[0] <= 3) and when[1] >= 16)

# (key, title for the book, pages for its bubble, when it fits).
# The test sees: s = this sniff's score, b = the last sniff's (or None), w = on a walk,
# t = (month, hour) or None. `anytime` facts are true wherever it is, so they can fill in
# when nothing else fits (a child in clean air should still hear where pollution comes from).
FACTS = (
    ("particles", "Tiny particles",
     ("Air pollution is tiny particles and gases floating in the air.",
      "Even the biggest of these particles are 30 times thinner than one of your hairs!"),
     lambda s, b, w, t: s < 60, True),
    ("unseen", "Can't see it",
     ("Air can look clean and still be dirty. The tiniest particles are too small to see.",
      "That's why I sniff. My nose tells us what our eyes can't!"),
     lambda s, b, w, t: s < 40, True),
    ("changing", "It changes",
     ("Air changes from place to place, sometimes in just a few steps.",
      "Wind and rain help too. They blow and wash dirty air away."),
     lambda s, b, w, t: b is not None and abs(s - b) >= 10, False),
    ("traffic", "Traffic",
     ("In towns, lots of dirty air comes from traffic: fumes from engines...",
      "...and dust from tyres and brakes wearing down. Even electric cars make that dust."),
     lambda s, b, w, t: s < 40 and w, True),
    ("fires", "Cosy fires",
     ("Wood fires and stoves feel cosy, but their smoke is full of tiny particles.",
      "About a fifth of the UK's particle pollution comes from fires at home."),
     lambda s, b, w, t: s < 60 and _winter_evening(t), True),
    ("indoors", "Indoors too",
     ("Air indoors can get stuffy too. Cooking makes lots of tiny particles.",
      "Opening a window or switching on the cooker fan lets them out."),
     lambda s, b, w, t: not w, False),
    ("lungs", "Growing lungs",
     ("Your lungs are still growing, and you breathe faster than grown-ups do.",
      "So clean air like this is extra good for you!"),
     lambda s, b, w, t: s >= 60, False),
    ("coughs", "Coughs",
     ("Dirty air can tickle your throat and make you cough.",
      "For people with asthma it can make breathing harder. Clean air helps everyone."),
     lambda s, b, w, t: s < 40, True),
    ("stronger", "Stronger lungs",
     ("Good news! When children breathe cleaner air, their lungs grow stronger.",
      "London cleaned up its traffic, and children's lungs there grew faster."),
     lambda s, b, w, t: s >= 80 or (b is not None and s - b >= 10), False),
    ("quiet", "The quiet way",
     ("On quiet back streets you breathe about a third less traffic pollution than on busy roads.",
      "Shall we take the quiet way?"),
     lambda s, b, w, t: s < 60 and w, False),
    ("kerb", "The kerb trick",
     ("Here's a trick: walk on the side of the pavement furthest from the cars.",
      "A little further away is a little bit cleaner."),
     lambda s, b, w, t: s < 60 and w, False),
    ("legs", "Legs beat cars",
     ("Walking, scooting and cycling make no fumes at all. Go us!",
      "And the air inside a car is often dirtier than out here on the pavement."),
     lambda s, b, w, t: s >= 60 and w, False),
)
ORDER  = tuple(f[0] for f in FACTS)
TITLES = {f[0]: f[1] for f in FACTS}
PAGES  = {f[0]: f[2] for f in FACTS}
_FITS  = {f[0]: f[3] for f in FACTS}
_ANY   = {f[0]: f[4] for f in FACTS}

def fitting(score, before, walking, when):
    """The facts that suit this sniff, in book order."""
    return [k for k in ORDER if _FITS[k](score, before, walking, when)]


class Book:
    """The facts the child has heard, and the pacing of new ones."""
    def __init__(self, path=None, save=True):
        self.path = path or BOOK_PATH
        self.saving = save            # with pretend air nothing is kept, and nothing is paced
        self.heard = []               # every fact the child has ever heard, in the order they heard them
        self.round = []               # the ones heard this time round (they come round again)
        self.day, self.today = None, 0
        self._last = None             # ticks of the last fact
        if save:
            try:
                with open(self.path) as f:
                    data = json.load(f)
                self.heard = [k for k in data.get("heard", []) if k in TITLES]
                self.round = [k for k in data.get("round", []) if k in TITLES]
                self.day, self.today = data.get("day"), int(data.get("today", 0))
            except (OSError, ValueError, TypeError, AttributeError):
                self.heard, self.round, self.day, self.today = [], [], None, 0

    def _save(self):
        if not self.saving:
            return
        try:
            with open(self.path, "w") as f:
                json.dump({"heard": self.heard, "round": self.round, "day": self.day, "today": self.today}, f)
        except OSError as e:
            print("facts: couldn't save the book:", e)

    def ready(self, now, ticks_diff, day):
        """May it tell the child one now? day is today's date as a number, or None if the
        clock isn't set (then only the gap applies)."""
        if not self.saving:
            return True
        if self._last is not None and ticks_diff(now, self._last) < GAP_S * 1000:
            return False
        return day is None or day != self.day or self.today < PER_DAY

    def pick(self, score, before, walking, when):
        """A fact for this sniff that the child hasn't heard this time round, or None. One that
        fits the moment first; failing that, one that is true anywhere."""
        if len(self.round) >= len(ORDER):
            self.round = []               # the child has heard them all: round they come again
        fresh = [k for k in ORDER if k not in self.round]
        for k in fitting(score, before, walking, when):
            if k in fresh:
                return k
        for k in fresh:
            if _ANY[k]:
                return k
        return None

    def told(self, key, now, day):
        if key not in self.heard:
            self.heard.append(key)
        if key not in self.round:
            self.round.append(key)
        self._last = now
        if day is not None:
            if day != self.day:
                self.day, self.today = day, 0
            self.today += 1
        self._save()

    def next(self, score, before, walking, when, now, ticks_diff, day):
        """Everything at once: if it may speak and has something fitting, mark it told
        and return its key."""
        if not self.ready(now, ticks_diff, day):
            return None
        key = self.pick(score, before, walking, when)
        if key:
            self.told(key, now, day)
        return key
