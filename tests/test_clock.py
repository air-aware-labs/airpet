# The clock's rules: which edge it's on, the ring, the morning line.
import sys, time
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import clock

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

def diff(a, b): return a - b

# which way is down
check(clock.edge((0.0, 0.0, 1.0)) is None and clock.edge((0.0, 0.0, -1.0)) is None, "flat, face up or face down: no edge")
check(clock.edge((0.0, -0.98, 0.1)) == ("y", -1) and clock.edge((0.0, 0.95, 0.2)) == ("y", 1), "stood on a long edge: y, either way up")
check(clock.edge((0.97, 0.1, 0.1)) == ("x", 1) and clock.edge((-0.9, 0.0, 0.3)) == ("x", -1), "stood on a short edge: x, either way")
check(clock.edge((0.5, 0.5, 0.7)) is None and clock.edge((0.6, 0.6, 0.4)) is None, "propped at an angle: nothing")

# a stand has to hold before the clock appears, and flat has to hold before it's back
s = clock.Stance()
up = (0.0, -1.0, 0.0); flat = (0.0, 0.0, 1.0)
changes = [s.update(up, t, diff) for t in range(0, 1400, 100)]
check(not any(changes) and not s.upright, "a second upright: not yet")
check(s.update(up, 1600, diff) and s.upright and s.edge == ("y", -1), "a second and a half: it's a clock")
check(not s.update(up, 5000, diff), "... and says so once")
s.update(flat, 5100, diff)
check(not s.update(up, 5300, diff) and s.upright, "a wobble through flat and back: still a clock")
s.update(flat, 6000, diff)
changes = [s.update(flat, t, diff) for t in range(6100, 7200, 100)]
check(any(changes) and not s.upright, "laid flat for most of a second: itself again")

# the ring: this hour, then the eleven after it
f = clock.Forecast()
check(f.ring(3600 * 100) == [None] * 12 and f.stale(0), "no forecast: an empty ring, and it's stale")
base = 1699999200                       # a unix timestamp on the hour
ts = [base + h * 3600 for h in range(24)]
scores = [90 - h * 3 for h in range(24)]
f.add(ts, scores, "Testville", day="2026-10-06", now=clock.to_device(base) + 1800)
now = clock.to_device(base) + 2 * 3600 + 1234      # a bit past two hours in
check(f.ring(now) == [84, 81, 78, 75, 72, 69, 66, 63, 60, 57, 54, 51], "the ring starts at this hour and runs twelve hours on: %s" % f.ring(now))
check(f.place == "Testville" and not f.stale(now), "it remembers where, and it's fresh")
check(f.ring(clock.to_device(base) + 20 * 3600)[4:] == [None] * 8, "past the end of the forecast the ring is blank")
check(f.stale(clock.to_device(base) + 7 * 3600), "six hours on it's stale")
f.add([base + 3600, None, base + 2 * 3600], [None, 50, 101.0], now=clock.to_device(base))
check(f.hours[clock.to_device(base) + 3600] is None and f.hours[clock.to_device(base) + 2 * 3600] == 100, "a null score is an unknown hour; a timestamp of null is skipped; scores are clamped")
f.add([base - 30 * 3600], [10], now=clock.to_device(base) + 3600)
check(clock.to_device(base) - 30 * 3600 not in f.hours, "hours more than a day old are forgotten")

# what to fetch, and when
f = clock.Forecast()
check(f.wants(1000, 9, "2026-10-06", "2026-10-07") == ["2026-10-06"], "morning, nothing known: today")
f.add(ts, scores, day="2026-10-06", now=1000)
check(f.wants(1200, 9, "2026-10-06", "2026-10-07") == [], "... then nothing until it's stale")
check(f.wants(1200, 13, "2026-10-06", "2026-10-07") == ["2026-10-07"], "from midday the ring reaches into tomorrow: fetch it")
f.add(ts, scores, day="2026-10-07", now=1300)
check(f.wants(1400, 18, "2026-10-06", "2026-10-07") == [], "both known: nothing")
check(f.wants(1300 + clock.FORECAST_FOR, 18, "2026-10-06", "2026-10-07") == ["2026-10-06", "2026-10-07"], "stale in the evening: both again")

# night, and the morning line
check(clock.is_night(23) and clock.is_night(3) and not clock.is_night(8) and not clock.is_night(20), "night is late evening to early morning")
check(clock.summary([80, 70, None, 60, 50, 40, 30, 20, None, 10, 90, 90]) == (60, 10), "the summary: the worst of the next few hours, and the worst of the afternoon")
check(clock.summary([None] * 12) == (None, None), "... or nothing")
check(clock.morning_line(85, 80) == "Lovely air today. Walk to school?", "a good day")
check(clock.morning_line(85, 35) == "Fresh now, stuffy later. Park later?", "good morning, poor afternoon")
check(clock.morning_line(45, 75) == "Stuffy now, better later. Quiet streets!", "poor morning, better afternoon")
check(clock.morning_line(30, 30) == "Stuffy today. Let's take the quiet way.", "a poor day, with somewhere nicer to try")
check(clock.morning_line(None, None).startswith("Morning!"), "no forecast yet: still a good morning")
check(all(len(clock.morning_line(a, b)) <= 40 for a in (None, 30, 85) for b in (None, 30, 85)), "every line fits the clock's bubble (40 characters of the small font)")
print("all clock tests passed")
