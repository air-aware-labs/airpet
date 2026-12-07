# The history store: readings folded into UK-local hours and days.
import sys, os, time
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import history as H

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

def at(y, mo, d, h, mi=0):
    return time.mktime((y, mo, d, h, mi, 0, 0, 0))

PATH = "/tmp/hist.json"
try: os.remove(PATH)
except OSError: pass

# British Summer Time: the clock is UTC, the chart is UK local
check(H.uk_offset(at(2026, 7, 1, 12)) == 3600 and H.uk_offset(at(2026, 1, 15, 12)) == 0, "BST in July, GMT in January")
check(H.uk_offset(at(2026, 10, 24, 12)) == 3600 and H.uk_offset(at(2026, 10, 25, 12)) == 0, "the clocks go back on the last Sunday of October (25th in 2026)")
check(H.uk_offset(at(2026, 3, 28, 12)) == 0 and H.uk_offset(at(2026, 3, 29, 12)) == 3600, "... and forward on the last Sunday of March (29th in 2026)")
check(H.local(at(2026, 10, 4, 23, 30))[:4] == (2026, 10, 5, 0), "23:30 UTC in summer is half past midnight tomorrow, locally")
check(H.local(at(2026, 10, 14, 12))[4] == 2, "14 Oct 2026 is a Wednesday")

h = H.History(PATH)
check(h.add(80, at(2000, 1, 1, 0, 5)) is False and h.days == {}, "nothing is filed until the clock is set")

now = at(2026, 10, 14, 14, 20)                      # 15:20 local
h.add(60, at(2026, 10, 14, 7, 10)); h.add(80, at(2026, 10, 14, 7, 50))    # two readings in the 8am hour (local)
h.add(40, now)
hours, hour_now = h.day(now)
check(hour_now == 15 and hours[8] == 70 and hours[15] == 40 and hours[9] is None, "the day view averages within an hour, in local time")
h.add(90, at(2026, 10, 12, 12))
week = h.week(now)
check(len(week) == 7 and week[-1][:2] == (2, 14) and week[-1][2] == 60 and week[4][:2] == (0, 12) and week[4][2] == 90 and week[5][2] is None,
      "the week view: seven days ending today, averages or None: %s" % week)
y, m, first_wd, ndays, today, avgs = h.month(now)
check((y, m, first_wd, ndays, today) == (2026, 10, 3, 31, 14) and avgs == {12: 90, 14: 60}, "the month view: October 2026 starts on a Thursday")
check(H.days_in(2028, 2) == 29 and H.days_in(2026, 2) == 28 and H.days_in(2026, 9) == 30, "days in a month")

h2 = H.History(PATH)
check(h2.day(now)[0][8] == 70 and not h2.demo, "history survives a reload")
for back in range(1, 12):
    h2.add(50, now - back * H.DAY, save=False)
check(len(h2.hours) == H.KEEP_HOURLY_DAYS and len(h2.days) == 12, "hourly detail is kept for a week or so; days for much longer")
print("all history tests passed")
