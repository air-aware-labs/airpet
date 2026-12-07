# outing.py on its own: setting off and stopping by motion, moving on, and its bag.
import json, sys, os
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import outing, walk

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

diff = lambda a, b: a - b

def carry(m, wobble, ms, start, step=100):
    for t in range(start, start + ms, step):
        m.feel(wobble, t, diff)
    return start + ms

# ---- moving ----
m = outing.Motion(0)
t = carry(m, 0.03, 30000, 0)
check(not m.moving(t, diff) and not m.set_off(t, diff), "held in a calm hand for half a minute: not moving, not out")
t = carry(m, 0.2, (outing.SET_OFF_S - 2) * 1000, t)
check(m.moving(t, diff) and not m.set_off(t, diff), "carried along, but only for a few seconds: moving, not yet out")
t = carry(m, 0.2, 3000, t)
check(m.set_off(t, diff), "carried along for %d seconds: out and about" % outing.SET_OFF_S)
t_m = t
bus = outing.Motion(0)
b = 0
for _ in range(outing.SET_OFF_S // 2 + 5):   # a bus: a bump every couple of seconds, calm between
    b = carry(bus, 0.12, 200, b)
    b = carry(bus, 0.02, 1800, b)
check(bus.set_off(b, diff), "a bus ride, bump after bump: out and about too")
stop = outing.Motion(0)
s_t = carry(stop, 0.2, outing.SET_OFF_S * 500, 0)
s_t = carry(stop, 0.001, 10000, s_t)                # a red light
s_t = carry(stop, 0.2, outing.SET_OFF_S * 500 + 2000, s_t)
check(stop.set_off(s_t, diff), "a ten-second stop on the way doesn't restart the count to setting off")
long_stop = outing.Motion(0)
l_t = carry(long_stop, 0.2, outing.SET_OFF_S * 500, 0)
l_t = carry(long_stop, 0.001, outing.SET_OFF_PAUSE_MS + 5000, l_t)
l_t = carry(long_stop, 0.2, outing.SET_OFF_S * 500, l_t)
check(not long_stop.set_off(l_t, diff), "... but a long stop does")
t = carry(m, 0.001, (outing.HOME_S - 10) * 1000, t_m)
check(not m.stopped(t, diff), "stood still a while, at the lights: still out")
t = carry(m, 0.001, 20000, t)
check(m.stopped(t, diff) and not m.set_off(t, diff), "still for %d seconds: the outing is over" % outing.HOME_S)
check(not m.stopped(t, diff, outing.WALKIES_HOME_S), "... but a walkies the child started waits %d minutes" % (outing.WALKIES_HOME_S // 60))
check(outing.Outing(0, walkies=True).walkies and outing.Outing(0, walkies=True).greeted and not outing.Outing(0).greeted,
      "a walkies from the menu needs no greeting; one it started itself does")

# ---- its own sniffs, and moving on ----
o = outing.Outing(0, place={1, 2, 3, 4})
o.feel(True, 0, diff)
for t in range(0, outing.SNIFF_EVERY * 1000 - 1000, 500):
    o.feel(True, t, diff)
check(not o.sniff_due(), "not yet a sniff of its own")
for t in range(t, t + 3000, 500):
    o.feel(True, t, diff)
check(o.sniff_due(), "after %d seconds of moving: a sniff of its own" % outing.SNIFF_EVERY)
o.began_sniff(True)
check(not o.sniff_due() and o.sniffs == 1, "... which starts the count again")
check(not o.moved_on({1, 2, 3, 5}), "the same networks in view as at home: not somewhere new")
check(o.moved_on({7, 8, 9}), "different networks: somewhere new")
check(not o.moved_on({7, 8, 9}), "... and sniffing there again isn't")
check(o.moved_on(walk.ANYWHERE), "pretend air: always somewhere new")
far = outing.Outing(0)
check(far.moved_on({1, 2}), "the first sniff out, with nothing to compare: somewhere new")
none = outing.Outing(0, place={1})
check(not none.moved_on(None), "no Wi-Fi in view, and hardly moved: not new")
for t in range(0, outing.MOVED_MS + 1000, 500):
    none.feel(True, t, diff)
check(none.moved_on(None), "no Wi-Fi in view, but a couple of minutes on the move: somewhere new")
o2 = outing.Outing(0)
o2.sniffs = outing.MAX_SNIFFS
o2._walked_ms = 10 ** 9
check(not o2.sniff_due(), "no more than %d sniffs of its own" % outing.MAX_SNIFFS)

# ---- its bag ----
path = "/tmp/test_bag.log"
outing.OLD_BAG_PATH = "/tmp/test_bag_old.json"
for p in (path, outing.OLD_BAG_PATH):
    try: os.remove(p)
    except OSError: pass
def lines():
    return [l for l in open(path).read().split("\n") if l]
aps = [{"mac": "aa:bb:cc:dd:ee:01", "rssi": -50}]
bag = outing.Bag(path)
check(len(bag) == 0 and not bag.ready() and bag.pending() is None, "an empty bag: nothing to unpack")
bag.add(1000, aps, True)
bag.add(1300, aps, False)
bag.add(None, [], True)
check(len(bag) == 3 and bag.pending() == 0 and not bag.ready(), "three sniffs in: none scored, not ready")
check(len(lines()) == 3, "each sniff is one line appended, not the whole bag rewritten")
again = outing.Bag(path)
check(len(again) == 3 and again.items[0]["aps"] == aps, "its bag survives a restart: a flat battery mid-outing")
check(bag.scored(0, 85, rand=lambda: 0.1) == "butterfly", "somewhere new in clean air: a find, picked once the air is known")
check(len(lines()) == 3 and bag.queued, "a score waits in memory for the stick's flush: no write on a lit screen")
bag.flush()
check(len(lines()) == 4 and [x.get("score") for x in outing.Bag(path).items] == [85, None, None], "flushed: one line, and a restart keeps the score")
check(bag.scored(1, 40) is None, "the same place: no find")
check(bag.pending() == 2 and not bag.ready(), "one still to score")
check(bag.scored(2, None) is None, "a sniff that couldn't be placed: no score and no find")
check(bag.ready(), "all scored: ready to unpack")
bag.flush()
check(all("aps" not in x for x in bag.items) and "aa:bb" not in open(path).read() and len(lines()) == 3, "all scored and flushed: the file is rewritten without the scans")
first, scores, best, finds = bag.summary()
check(first == 1000 and scores == [85, 40, None] and best == 85 and finds == ["butterfly"], "what the outing came to: %s" % ((first, scores, best, finds),))
check(bag.waiting() == 0 and not bag.full(), "scored sniffs don't count against the bag: only those waiting to be scored")

# scores go by the sniff's id, so a lost line can't shift them onto the wrong sniff
bag.add(1500, aps, True)
with open(path, "a") as f:
    f.write('{"op": "add", "t": 17')               # a flat battery mid-write
torn = outing.Bag(path)
check(len(torn) == 4 and "\"t\": 17" not in open(path).read(), "a torn line is skipped, and the file rewritten so the next line can't join it")
torn.add(1600, aps, False)
check([x["t"] for x in outing.Bag(path).items] == [1000, 1300, None, 1500, 1600], "... so a sniff added after it reads back")
real = torn.path
torn.path = "/tmp/no_such_dir/bag.log"          # an append that fails (a full flash, say)
torn.add(1700, aps, False)
torn.path = real
check(torn.dirty, "a failed write is remembered...")
torn.add(1800, aps, False)
torn.scored(3, 66); torn.scored(5, 77); torn.flush()
back = outing.Bag(path)
check([x["t"] for x in back.items] == [1000, 1300, None, 1500, 1600, 1700, 1800], "... and the next save rewrites from memory, so nothing goes missing")
check({x["t"]: x.get("score") for x in back.items}[1500] == 66 and {x["t"]: x.get("score") for x in back.items}[1700] == 77,
      "... and each score is on its own sniff")

# scans left on the flash by a power cut in the last rewrite go at the next start
with open(path, "w") as f:
    f.write(json.dumps({"op": "add", "id": 0, "t": 5, "aps": aps, "new": False}) + "\n" +
            json.dumps({"op": "score", "id": 0, "score": 50, "find": None}) + "\n")
check(outing.Bag(path).ready() and "aa:bb" not in open(path).read(), "all scored but the scans still on flash: rewritten at start")

bag = outing.Bag(path)
for _ in range(outing.BAG_MAX):
    bag.add(2000, aps, False)
check(bag.full() and bag.waiting() == outing.BAG_MAX, "the bag holds %d waiting to be scored" % outing.BAG_MAX)
bag.clear()
check(len(outing.Bag(path)) == 0 and open(path).read() == "", "unpacked: empty, on the flash too")

# past SCORED_MAX scored sniffs nobody unpacked, the oldest go, and their finds come back for the shelf
for i in range(outing.SCORED_MAX):
    bag.add(i, aps, i == 0)
    bag.scored(i, 90, rand=lambda: 0.1)
bag.flush()
got = bag.add(9999, aps, False)
check(got == ["butterfly"] and len(bag) == outing.SCORED_MAX and bag.items[0]["t"] == 1 and len(outing.Bag(path)) == outing.SCORED_MAX,
      "a bag never unpacked stays bounded, and the oldest find goes to the shelf: %s" % got)
bag.clear()

# the bag as it was before 4 Nov 2026, one JSON list: moved over, then removed
os.remove(path)
old = [{"t": 5, "score": 60, "find": None}, {"t": 6, "aps": aps, "new": True}]
with open(outing.OLD_BAG_PATH, "w") as f:
    json.dump(old, f)
stuck = outing.Bag("/tmp/no_such_dir/bag.log")    # the new file can't be written (a full flash)
check("test_bag_old.json" in os.listdir("/tmp") and len(stuck) == 2, "a migration that can't write keeps the old file")
moved = outing.Bag(path)
check([x.get("score") for x in moved.items] == [60, None] and moved.pending() == 1 and "test_bag_old.json" not in os.listdir("/tmp"),
      "the old bag is moved over and only then removed")
with open(outing.OLD_BAG_PATH, "w") as f:
    json.dump(old, f)
check(len(outing.Bag(path)) == 2 and "test_bag_old.json" not in os.listdir("/tmp"), "an old file left beside a new one (a cut-short move) is removed")
check(outing.iso(0)[:4] in ("1970", "2000") and outing.iso(0).endswith("T00:00:00Z"), "times go to the API as ISO 8601 UTC: %s" % outing.iso(0))
print("all outing tests passed")
