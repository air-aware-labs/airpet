# The walk's rules and its shelf of finds: no screen, no network.
import sys, os, time
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import walk

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

def diff(a, b): return a - b
def seq(*values):
    it = iter(values)
    return lambda: next(it)

# what it finds depends on the air: the rarest only in the cleanest
check(len(walk.ORDER) == 12 and [walk.TIERS[k] for k in walk.ORDER] == [0] * 4 + [1] * 4 + [2] * 4, "twelve finds, four to a tier, in shelf order")
for score in (5, 39, 59):
    got = set(walk.pick(score, seq(r / 20, q / 4)) for r in range(20) for q in range(4))
    check(got == set(walk.ORDER[:4]), "air %d: only the everyday finds" % score)
got = set(walk.pick(70, seq(r / 20, q / 4)) for r in range(20) for q in range(4))
check(got == set(walk.ORDER[:8]), "good air: everyday and good-air finds, never the rarest")
got = set(walk.pick(92, seq(r / 20, q / 4)) for r in range(20) for q in range(4))
check(got == set(walk.ORDER), "the cleanest air: anything, the rarest included")
check(walk.pick(92, seq(0.999, 0.999)) in walk.ORDER and walk.pick(5, seq(0.0, 0.0)) == "pebble", "the ends of the dice are safe")
check(walk.pick(80) in walk.ORDER, "... and it rolls its own dice when given none")

check(walk.found_words("daisy", 75) == "A daisy!" and walk.found_words("acorn", 75) == "An acorn!", "it says what it found")
check(walk.found_words("pebble", 30) == "A pebble! Smelly here, let's go.", "in poor air the find still counts, and it suggests moving on")
check(all(len(walk.found_words(k, 10)) <= 36 for k in walk.ORDER if walk.TIERS[k] == 0), "... in words that fit its speech bubble")

# its shelf: counts, kept across restarts
path = "/tmp/pompom_finds_test.json"
try: os.remove(path)
except OSError: pass
s = walk.Shelf(path)
check(s.counts == {} and s.kinds() == 0, "an empty shelf to begin with")
check(s.add("daisy") == 1 and s.add("daisy") == 2 and s.add("pebble") == 1, "each find is counted")
check(walk.Shelf(path).counts == {"daisy": 2, "pebble": 1}, "... and remembered")
open(path, "w").write("not json")
check(walk.Shelf(path).counts == {}, "a spoilt file is an empty shelf, not a crash")
open(path, "w").write('{"daisy": 3, "unicorn": 9, "leaf": 0}')
check(walk.Shelf(path).counts == {"daisy": 3}, "... and only real finds come back")
os.remove(path)
pretend = walk.Shelf(path, save=False); pretend.add("leaf")
try: os.stat(path); kept = True
except OSError: kept = False
check(pretend.counts == {"leaf": 1} and not kept, "pretend air's finds are shown but never written down")

# footsteps: jolts are steps, however long each one lasts; two close together = walking
w = walk.Walk(0)
t = 0
for i in range(10):                       # ten footfalls, half a second apart
    for dev in (0.3, 0.3, 0.05, 0.05, 0.05):
        w.feel(dev, t, diff); t += 100
check(w.steps == 10, "ten jolts are ten steps, not one per tick of each jolt: %d" % w.steps)
check(w.moving(t, diff), "and it's walking")
check(not w.moving(t + 5000, diff), "five seconds without a step: standing still")
w2 = walk.Walk(0)
for i in range(20): w2.feel(0.3 if i % 2 else 0.0, i * 50, diff)
check(w2.steps <= 5, "a rattle faster than footsteps isn't twenty steps: %d" % w2.steps)
w3 = walk.Walk(0); w3.feel(0.02, 100, diff); w3.feel(0.1, 200, diff)
check(w3.steps == 0, "being held still isn't walking")

# it sniffs by itself every three minutes of WALKING, ten times at most
def stride(w, t, seconds):
    for i in range(seconds * 2):
        w.feel(0.3, t, diff); w.feel(0.0, t + 250, diff); t += 500
    return t
w = walk.Walk(0)
t = stride(w, 0, 170)
check(not w.sniff_due(), "under three minutes of walking: no sniff yet")
for i in range(600): t += 1000; w.feel(0.0, t, diff)      # ten minutes stood still
check(not w.sniff_due(), "standing about doesn't count towards the next sniff")
w._still_since = t                                        # (the child set off again)
t = stride(w, t, 15)
check(w.sniff_due(), "three minutes of walking, all told: time for a sniff")
w.began_sniff(True)
check(not w.sniff_due() and w.sniffs == 1, "a sniff starts the three minutes again")
w.began_sniff(False)
check(w.sniffs == 1, "the sniffs the child asks for don't use up its ten")
for i in range(walk.MAX_SNIFFS - 1):
    w._walked_ms = walk.SNIFF_EVERY * 1000; check(w.sniff_due(), "sniff %d is allowed" % (i + 2)) if i == 0 else None; w.began_sniff(True)
w._walked_ms = walk.SNIFF_EVERY * 1000
check(not w.sniff_due() and w.over(t, diff), "after ten sniffs of its own there are no more, and it's time for home")

# going home by itself
w = walk.Walk(1000)
check(not w.over(1000 + 299000, diff), "stood still for under five minutes: still out")
check(w.over(1000 + 300000, diff), "five minutes without moving: it takes itself home")
w = walk.Walk(0); t = stride(w, 0, 20)
check(not w.over(t + 200000, diff) and w.over(t + 301000, diff), "... counted from when the child last walked")

# a find needs somewhere new
here, there, nearby = set((1, 2, 3, 4)), set((7, 8, 9)), set((1, 2, 3, 9))
check(walk.same_place(here, nearby) and not walk.same_place(here, there) and not walk.same_place(here, None), "places: mostly the same networks is the same spot")
w = walk.Walk(0, place=here)
check(w.sniffed(70, here, seq(0.0, 0.0)) is None, "a sniff where the child started: nothing new to find")
check(w.sniffed(70, nearby, seq(0.0, 0.0)) is None, "a few steps along the same street: still nothing")
check(w.sniffed(70, there, seq(0.0, 0.0)) == "daisy", "somewhere new, in good air: a daisy")
check(w.sniffed(30, there, seq(0.0, 0.0)) is None, "sniffing the same new spot twice finds nothing more")
check(w.sniffed(30, here, seq(0.0, 0.0)) == "pebble" and w.finds == ["daisy", "pebble"], "back where the child began is somewhere new again; poor air, a pebble")
check(w.best == 70, "the best air of the walk is remembered")
w = walk.Walk(0)
check(w.sniffed(85, here, seq(0.0, 0.0)) == "butterfly", "no earlier sniff to compare with: the first one finds something")
w = walk.Walk(0, place=here)
check(w.sniffed(60, None, seq(0.9, 0.0)) is None, "no Wi-Fi in sight and no steps taken: nothing")
w.steps = walk.STEPS_MOVED
check(w.sniffed(60, None, seq(0.9, 0.0)) == "pebble", "no Wi-Fi, but it has walked: its paws say it's somewhere new")
check(w.sniffed(60, None, seq(0.9, 0.0)) is None, "... once per stretch of walking")
w = walk.Walk(0)
check(w.sniffed(50, walk.ANYWHERE, seq(0.0, 0.5)) and w.sniffed(50, walk.ANYWHERE, seq(0.0, 0.5)), "pretend air: every sniff is somewhere new")

w = walk.Walk(0, place=here)
w.steps = 432
for place, score in ((there, 88), (here, 62), (there, 30)): w.sniffed(score, place, seq(0.0, 0.0))
check(w.summary(14 * 60000 + 5000, diff) == (14, 432, 88, [("pebble", 1), ("daisy", 1), ("butterfly", 1)]), "the summary: minutes, steps, best air, finds in shelf order: %s" % (w.summary(14 * 60000 + 5000, diff),))
check(walk.Walk(0).summary(20000, diff) == (1, 0, None, []), "a walk that went nowhere still sums up")
print("all walk tests passed")
