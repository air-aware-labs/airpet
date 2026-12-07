# outing.py — out and about with the pocket AirPet (StickS3), and its bag of sniffs.
#
# No button starts an outing: carried along for a few seconds (walking, a bus, a car) and
# it's out; still for a couple of minutes and it's over. While out it sniffs by itself
# every few minutes of moving, and a sniff where they've moved on since the last turns
# something up (walk.pick: better air, nicer finds). Sniffing is the same in and out of an
# outing; only finds need one.
#
# With no Wi-Fi it can't ask what the air is like, so a sniff goes in its bag instead:
# the Wi-Fi scan and the time. Home on Wi-Fi, each is scored for the time it was taken
# (the score endpoint's `time`), its find is picked, and the scan is thrown away. Then
# the bag is ready to unpack. The scans are location-revealing: they live in the bag file
# only until they're scored, and are never logged or shown.
#
# This module is rules only: it draws nothing and touches no hardware beyond the bag's
# file, so all of it runs under the tests.
import json
import os
import time

import walk

SET_OFF_S   = 3 * 60      # carried along this long and it's out by itself: a backstop for a walkies the child forgot
                          # to start (6 Nov 2026: started by hand from the menu, so the child sees the lead go on; 10 s before)
HOME_S      = 2 * 60      # still this long and an outing it started itself is over
WALKIES_HOME_S = 10 * 60  # ... and a walkies the child started: a bus stop or a queue mustn't end it
MOVE_WOBBLE = 0.08        # g: the accelerometer's spread (stick_input.Body.wobble) above this is being
                          # carried along. A calm hand is under 0.06 (the cuddle's top), a footstep far above
MOVING_MS   = 2500        # a jolt this recent still counts as moving: steps and bumps come and go
SET_OFF_PAUSE_MS = 30000  # a pause this short (a red light, a kerb, a queue) doesn't restart the count to setting off
SNIFF_EVERY = walk.SNIFF_EVERY   # seconds of moving between the sniffs it takes itself
MAX_SNIFFS  = 40                 # ... and how many of those an outing gets: two hours of moving. Ten (the CoreS3
                                 # walk's) ran out 34 min into a 47-min trip (5 Nov 2026); the bag holds 200
MOVED_MS    = 2 * 60 * 1000      # with no Wi-Fi to go by, this much moving since the last find is somewhere new
BAG_PATH    = "/flash/pompom_bag.log"    # append-only: see Bag
OLD_BAG_PATH = "/flash/pompom_bag.json"  # the whole-list file before 4 Nov 2026, read once and removed
BAG_MAX     = 200         # sniffs waiting to be scored that its bag holds: each costs a credit when it's scored
SCORED_MAX  = 200         # scored sniffs left unpacked: past this the oldest go, their finds to the shelf


def iso(t):
    """A timestamp as the API wants it: ISO 8601, UTC."""
    tm = time.gmtime(t)
    return "%04d-%02d-%02dT%02d:%02d:%02dZ" % tm[:6]


class Motion:
    """Is it being carried along? Fed the wobble every tick."""
    def __init__(self, now):
        self._last_move = None
        self._moving_since = None
        self._still_since = now

    def feel(self, wobble, now, ticks_diff):
        if wobble is not None and wobble >= MOVE_WOBBLE:
            self._last_move = now
            if self._moving_since is None:
                self._moving_since = now
        if self.moving(now, ticks_diff):
            self._still_since = now
        elif self._last_move is None or ticks_diff(now, self._last_move) > SET_OFF_PAUSE_MS:
            self._moving_since = None

    def still_from(self, now):
        """Count stillness from now: a walkies started after it lay on a table for a while
        must not end at once."""
        self._still_since = now

    def moving(self, now, ticks_diff):
        return self._last_move is not None and ticks_diff(now, self._last_move) <= MOVING_MS

    def set_off(self, now, ticks_diff):
        return self._moving_since is not None and ticks_diff(now, self._moving_since) >= SET_OFF_S * 1000

    def stopped(self, now, ticks_diff, after_s=HOME_S):
        return ticks_diff(now, self._still_since) >= after_s * 1000


class Outing:
    """One outing, from setting off to standing still."""
    def __init__(self, now, place=None, walkies=False):
        self.started = now
        self.walkies = walkies        # started by the child from the menu, not by being carried
        self.greeted = walkies        # one it started itself: say so when the child next looks
        self.place = place            # where it last sniffed: a Wi-Fi fingerprint (hashes), or None
        self.sniffs = 0               # the ones it took itself (the child's are free of the cap)
        self.finds = []
        self._walked_ms = 0           # moving since its last sniff
        self._since_new_ms = 0        # moving since the last somewhere-new
        self._last_feel = now

    def feel(self, moving, now, ticks_diff):
        dt = ticks_diff(now, self._last_feel)
        self._last_feel = now
        if moving:
            dt = min(dt, 1000)        # a long animation isn't a long walk
            self._walked_ms += dt
            self._since_new_ms += dt

    def sniff_due(self):
        return self.sniffs < MAX_SNIFFS and self._walked_ms >= SNIFF_EVERY * 1000

    def began_sniff(self, own):
        self._walked_ms = 0
        if own:
            self.sniffs += 1

    def moved_on(self, place):
        """A sniff here: have they moved on since the last? place is this spot's Wi-Fi
        fingerprint (None with no Wi-Fi in view, walk.ANYWHERE to always count as new)."""
        if place == walk.ANYWHERE:
            moved = True
        elif place and self.place:
            moved = not walk.same_place(place, self.place)
        elif place and self.place is None and self.sniffs == 0 and not self.finds:
            moved = True              # the first sniff out: nothing to compare with
        else:
            moved = self._since_new_ms >= MOVED_MS   # no Wi-Fi: go by how long they've been moving
        if place and place != walk.ANYWHERE:
            self.place = place
        if moved:
            self._since_new_ms = 0
        return moved


class Bag:
    """The sniffs it took with no Wi-Fi. Each is {"id", "t": when or None, "aps": the
    scan, "new": somewhere new?} until it's scored, then {"id", "t", "score" (None: couldn't
    tell where), "find"}: the scan is gone.

    On flash it is append-only (4 Nov 2026): one JSON line a change ("add" with the scan,
    "score" by the sniff's id), so a save costs the same with 5 sniffs or 200; rewriting
    the whole file grew with the bag, and a flash write averages 350 ms. Scores wait in
    memory until flush() (the stick calls it with its logs, when the screen is dark): a
    lost score is only asked again. Once nothing waits to be scored the file is rewritten
    without the scans. Any write that fails, or a line that won't read, makes the next
    save a full rewrite from memory, so the file never drifts from the bag."""
    def __init__(self, path=None, save=True):
        self.path = path or BAG_PATH
        self.saving = save
        self.items, self.queued, self.dirty, self.next_id = [], [], False, 0
        if save:
            self._load()

    def _load(self):
        scans = False
        try:
            with open(self.path) as f:
                text = f.read()
        except OSError:
            self._migrate()
            return
        for line in text.split("\n"):
            if not line:
                continue
            try:
                op = json.loads(line)
            except ValueError:
                self.dirty = True                # a torn line: rewrite before the next append joins it
                continue
            scans = self._apply(op) or scans
        self.next_id = max([x.get("id", -1) for x in self.items] + [-1]) + 1
        self._drop_old()                         # a migration cut short after its rewrite
        if self.dirty or (scans and self.pending() is None):
            self._compact()                      # scored scans left behind by a power cut leave now

    def _migrate(self):
        """The bag as it was before 4 Nov 2026: one JSON list, rewritten whole."""
        try:
            with open(OLD_BAG_PATH) as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        self.items = [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
        for i, x in enumerate(self.items):
            x["id"] = i
        self.next_id = len(self.items)
        if self._compact():
            self._drop_old()                     # only once the new file holds it

    def _drop_old(self):
        try:
            os.remove(OLD_BAG_PATH)
        except OSError:
            pass

    def _apply(self, op):
        """Replay one line; True if it put a scan in the bag."""
        if not isinstance(op, dict):
            return False
        kind = op.get("op")
        if kind == "add" or kind == "item":
            x = dict(op)
            del x["op"]
            self.items.append(x)
            return "aps" in x
        if kind == "score":
            for j, x in enumerate(self.items):
                if x.get("id") == op.get("id"):
                    self.items[j] = {"id": x["id"], "t": x.get("t"), "score": op.get("score"), "find": op.get("find")}
        return False

    def _append(self, ops):
        """Append ops, one line each; after any failure, rewrite from memory instead."""
        if not self.saving or not ops:
            return True
        if self.dirty:
            return self._compact()
        try:
            with open(self.path, "a") as f:
                f.write("".join(json.dumps(op) + "\n" for op in ops))
            return True
        except OSError as e:
            print("outing: couldn't save its bag:", e)
            self.dirty = True
            return False

    def _compact(self):
        """Rewrite the file as just the items, written beside and renamed over: "w"
        truncates first, so a full flash would lose the bag it has just promised to keep."""
        if not self.saving:
            return True
        try:
            with open(self.path + ".new", "w") as f:
                for x in self.items:
                    op = {"op": "item"}
                    op.update(x)
                    f.write(json.dumps(op) + "\n")
            os.rename(self.path + ".new", self.path)
            self.dirty, self.queued = False, []
            return True
        except OSError as e:
            print("outing: couldn't save its bag:", e)
            self.dirty = True
            return False

    def flush(self):
        """Write the scores waiting in memory; with nothing left to score, the file is
        rewritten so the scans leave the flash."""
        if not self.queued and not self.dirty:
            return
        ops, self.queued = self.queued, []
        if self.pending() is None and self.items:
            self._compact()
        elif not self._append(ops):
            self.queued = ops + self.queued       # kept for the next try (the rewrite needs none)

    def __len__(self):
        return len(self.items)

    def waiting(self):
        """How many sniffs are still to be scored."""
        return len([x for x in self.items if "aps" in x])

    def full(self):
        """Only sniffs waiting to be scored count: a scored bag nobody unpacked must not
        stop the next outing's sniffs (4 Nov 2026, a whole trip lost to "bag full")."""
        return self.waiting() >= BAG_MAX

    def add(self, t, aps, new):
        """Keep a sniff, at once: it is a promise. Past SCORED_MAX scored sniffs nobody
        unpacked, the oldest go; their finds are returned, for the shelf."""
        finds = []
        scored = [x for x in self.items if "aps" not in x]
        if len(scored) >= SCORED_MAX:
            old = scored[:len(scored) - SCORED_MAX + 1]
            finds = [x["find"] for x in old if x.get("find")]
            self.items = [x for x in self.items if x not in old]
            self.dirty = True                    # the file has them: rewrite with this add
        x = {"id": self.next_id, "t": t, "aps": aps, "new": bool(new)}
        self.next_id += 1
        self.items.append(x)
        op = {"op": "add"}
        op.update(x)
        self._append([op])
        return finds

    def pending(self):
        """The first sniff still to be scored (its index), or None."""
        for i, x in enumerate(self.items):
            if "aps" in x:
                return i
        return None

    def scored(self, i, score, rand=None):
        """Sniff i came back as score (None: its scan couldn't be placed). Picks its find
        if it was somewhere new, and forgets the scan. Saved by flush()."""
        x = self.items[i]
        find = walk.pick(score, rand) if x.get("new") and score is not None else None
        self.items[i] = {"id": x.get("id"), "t": x.get("t"), "score": score, "find": find}
        self.queued.append({"op": "score", "id": x.get("id"), "score": score, "find": find})
        return find

    def trip(self):
        """[(when taken or None, score or None)] in the order taken: the trip page's moments."""
        return [(x.get("t"), x.get("score")) for x in self.items]

    def ready(self):
        return bool(self.items) and self.pending() is None

    def summary(self):
        """(when the first was taken or None, [score per sniff], best or None, [finds, each once])."""
        scores = [x.get("score") for x in self.items]
        known = [s for s in scores if s is not None]
        finds = []
        for x in self.items:
            if x.get("find") and x["find"] not in finds:
                finds.append(x["find"])
        first = self.items[0].get("t") if self.items else None
        return first, scores, (max(known) if known else None), finds

    def clear(self):
        self.items, self.queued = [], []
        self._compact()
