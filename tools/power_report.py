# power_report.py — reads AirPet's power log (shared.PowerLog, fetched by `just power-report`)
# and says how long a charge lasts and how long charging takes. Runs under the MicroPython
# container like the tests, so nothing is needed on the host.
#
# Each stretch on battery or on the charger becomes one row: how long, the level at its
# start and end, the rate, and the hours a full charge would last (or take) at that rate.
# Samples are timed by the clock column, so a restart (every deploy and every fetch of this
# log restarts it) doesn't end a run; only a sample taken before the clock was set falls
# back to uptime, and a boot does end a run there. The boots are listed first, by time.
import sys
import time

def entries(path):
    for line in open(path).read().split("\n"):
        cols = line.split("\t")
        if len(cols) < 3:
            continue                                        # a blank line, or a torn one
        when = None if cols[0] == "-" else int(cols[0])
        if len(cols) == 3 and cols[2].startswith("boot"):
            yield ("boot", when, int(cols[1]), cols[2][6:])
        elif len(cols) >= 5:
            level = None if cols[2] == "-" else int(cols[2])
            mv = None if cols[3] == "-" else int(cols[3])
            state = "usb" if cols[4] == "chg" else cols[4]    # the charging flag flickers: one state
            yield ("sample", when, int(cols[1]), (level, mv, state))
            if len(cols) > 5 and "doze=" in cols[5]:
                print("%s %s: %s" % (clock(when) if when is not None else "+" + cols[1] + "s", state, cols[5]))

def runs(items):
    """Consecutive samples with the same power source. A boot ends a run only when the
    samples around it have no clock time to be joined by."""
    run = []
    for kind, when, up, what in items:
        if kind == "boot":
            if run and run[-1][0] is None:
                yield run
                run = []
            continue
        t = when if when is not None else up
        if run and (what[2] != run[-1][3] or (run[-1][0] is None) != (when is None)):
            yield run
            run = []
        run.append((when, t, what[0], what[2]))
    if run:
        yield run

def hms(s):
    return "%dh%02dm" % (s // 3600, (s % 3600) // 60)

def clock(when):
    t = time.localtime(when)
    return "%02d:%02d" % (t[3], t[4])

def report(path):
    items = list(entries(path))
    boots = [(when, up, why) for kind, when, up, why in items if kind == "boot"]
    if boots:
        print("boots: " + ", ".join(("%s %s" % (clock(when), why)) if when is not None else ("+%s %s" % (hms(up), why))
                                    for when, up, why in boots))
    print("%-8s %-9s %-6s %-6s %-10s %s" % ("state", "for", "from", "to", "rate", "a full charge"))
    shown = 0
    for run in runs(items):
        hours = (run[-1][1] - run[0][1]) / 3600
        levels = [r[2] for r in run if r[2] is not None]
        if hours < 0.25 or len(levels) < 2:
            continue
        shown += 1
        rate = (levels[0] - levels[-1]) / hours              # points lost per hour; negative = charging
        if run[0][3] == "bat":
            state, whole = "battery", ("about %s" % hms(int(100 / rate * 3600))) if rate > 0 else ""
        elif rate < -0.5:
            state, whole = "charging", "about %s to fill" % hms(int(100 / -rate * 3600))
        else:
            state, whole = "on USB", "full, or not charging"
        since = (" from %s" % clock(run[0][0])) if run[0][0] is not None else ""
        print("%-8s %-9s %-6s %-6s %-10s %s%s" % (state, hms(run[-1][1] - run[0][1]), "%d%%" % levels[0], "%d%%" % levels[-1],
                                                 "%+.1f %%/h" % -rate, whole, since))
    if not shown:
        print("(no stretch of a quarter of an hour yet: leave it be and look again later)")

report(sys.argv[1] if len(sys.argv) > 1 else "power.log")
