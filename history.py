# history.py — what the air has been like: every reading, folded into hours and days.
#
# Each successful poll adds the instantaneous score here. Hours are kept for about a
# week (the day chart), days for about a year (the week and month charts). Everything is
# an average, stored as [sum, count] so readings can keep being folded in.
#
# Times are UK local time, because "today" and "Tuesday" are what a person means; the
# device's clock is UTC (NTP), so British Summer Time is worked out here. Nothing is
# logged until the clock has been set: a reading filed under the year 2000 is worse than
# no reading. Only the score is kept — never where it was.

import json
import os
import time

PATH = "/flash/pompom_history.json"
KEEP_HOURLY_DAYS = 8
KEEP_DAYS = 400
DAY = 86400


def _last_sunday(year, month):
    # the day-of-month of the last Sunday (both months that matter have 31 days)
    wd = time.localtime(time.mktime((year, month, 31, 12, 0, 0, 0, 0)))[6]   # Mon = 0
    return 31 - ((wd - 6) % 7)

def uk_offset(t):
    """Seconds to add to UTC for UK local time: 3600 during British Summer Time."""
    year = time.localtime(t)[0]
    start = time.mktime((year, 3, _last_sunday(year, 3), 1, 0, 0, 0, 0))
    end = time.mktime((year, 10, _last_sunday(year, 10), 1, 0, 0, 0, 0))
    return 3600 if start <= t < end else 0

def local(t):
    """(year, month, day, hour, weekday Mon=0) in UK local time for a UTC timestamp."""
    tm = time.localtime(t + uk_offset(t))
    return tm[0], tm[1], tm[2], tm[3], tm[6]

def key(y, m, d):
    return "%04d-%02d-%02d" % (y, m, d)

def clock_ok(t):
    return time.localtime(t)[0] >= 2024

def days_in(year, month):
    if month == 2:
        return 29 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 28
    return 30 if month in (4, 6, 9, 11) else 31

def _avg(pair):
    return pair[0] / pair[1] if pair and pair[1] else None


class History:
    def __init__(self, path=None):
        self.path = path or PATH
        self.hours = {}          # "YYYY-MM-DD" -> 24 x [sum, count]
        self.days = {}           # "YYYY-MM-DD" -> [sum, count]
        self.demo = False        # set by the demo-data tool, so charts can say so
        try:
            with open(self.path) as f:
                s = json.load(f)
            self.hours = s.get("hours", {})
            self.days = s.get("days", {})
            self.demo = bool(s.get("demo", False))
        except (OSError, ValueError):
            pass

    def add(self, score, t=None, save=True):
        """File one reading. Returns False (and files nothing) if the clock isn't set."""
        t = time.time() if t is None else t
        if not clock_ok(t):
            return False
        y, m, d, h, _ = local(t)
        k = key(y, m, d)
        hours = self.hours.get(k)
        if hours is None:
            hours = self.hours[k] = [[0, 0] for _ in range(24)]
        hours[h][0] += score
        hours[h][1] += 1
        day = self.days.get(k)
        if day is None:
            day = self.days[k] = [0, 0]
        day[0] += score
        day[1] += 1
        self._prune()
        if save:
            self.save()
        return True

    def _prune(self):
        for store, keep in ((self.hours, KEEP_HOURLY_DAYS), (self.days, KEEP_DAYS)):
            if len(store) > keep:
                for k in sorted(store)[:len(store) - keep]:
                    del store[k]

    def save(self):
        try:
            with open(self.path + ".tmp", "w") as f:
                json.dump({"hours": self.hours, "days": self.days, "demo": self.demo}, f)
            os.rename(self.path + ".tmp", self.path)
        except OSError as e:
            print("history: could not save:", e)

    # ---- what the charts ask for ----
    def day(self, t=None):
        """Today's 24 hourly averages (None where there's no reading), and the hour now."""
        t = time.time() if t is None else t
        y, m, d, h, _ = local(t)
        hours = self.hours.get(key(y, m, d))
        return [(_avg(p) if hours else None) for p in (hours or [None] * 24)], h

    def week(self, t=None):
        """The last seven days, oldest first: (weekday Mon=0, day of month, average or None)."""
        t = time.time() if t is None else t
        out = []
        for back in range(6, -1, -1):
            y, m, d, _, wd = local(t - back * DAY)
            out.append((wd, d, _avg(self.days.get(key(y, m, d)))))
        return out

    def month(self, t=None):
        """This month: (year, month, weekday of the 1st Mon=0, days in it, today, {day: average})."""
        t = time.time() if t is None else t
        y, m, d, _, wd = local(t)
        first_wd = (wd - (d - 1)) % 7
        avgs = {}
        for dd in range(1, days_in(y, m) + 1):
            a = _avg(self.days.get(key(y, m, dd)))
            if a is not None:
                avgs[dd] = a
        return y, m, first_wd, days_in(y, m), d, avgs
