# day_report.py — reads AirPet's day log (shared.FlashLog, fetched by `just day-report`)
# and prints the day in order, then a summary: how often it woke, sniffed, joined and
# failed to join, went out, and what went wrong. Runs under the MicroPython container like
# the tests. Times are the device's clock (UTC) once NTP has set it; before that, uptime.
import sys
import time

def clock(when, up):
    if when != "-":
        t = time.localtime(int(when))
        return "%02d/%02d %02d:%02d:%02d" % (t[2], t[1], t[3], t[4], t[5])
    return "        +%6ss" % up

def report(path):
    counts = {}
    sniffs = {}
    joins = {"ok": 0, "fail": 0}
    fails = {}
    errors = []
    outings = 0
    for line in open(path).read().split("\n"):
        cols = line.split("\t")
        if len(cols) < 3:
            continue
        when, up, what = cols[0], cols[1], cols[2]
        detail = cols[3] if len(cols) > 3 else ""
        print("%s  %-6s %s" % (clock(when, up), what, detail))
        counts[what] = counts.get(what, 0) + 1
        if what == "sniff":
            sniffs[detail] = sniffs.get(detail, 0) + 1
        if what == "join":
            if detail.startswith("ok"):
                joins["ok"] += 1
            else:
                joins["fail"] += 1
                why = detail.split(" ")[1] if " " in detail else "?"
                fails[why] = fails.get(why, 0) + 1
        elif what == "out" and detail == "start":
            outings += 1
        elif what == "error":
            errors.append(detail)
    print()
    print("boots %d, wakes %d, sleeps %d, sniffs %d (%d pressed, %d own, %d repeats), polls %d, outings %d" % (
        counts.get("boot", 0), counts.get("wake", 0), counts.get("sleep", 0), counts.get("sniff", 0),
        sniffs.get("pressed", 0), sniffs.get("own", 0), sniffs.get("repeat", 0), counts.get("poll", 0), outings))
    print("joins: %d ok, %d failed%s" % (joins["ok"], joins["fail"],
                                         (" (" + ", ".join("%s %d" % kv for kv in sorted(fails.items())) + ")") if fails else ""))
    print("bag lines %d, radio off %d, slow ticks %d, errors %d" % (counts.get("bag", 0), counts.get("radio", 0), counts.get("slow", 0), len(errors)))
    for e in errors[:10]:
        print("  error:", e)

report(sys.argv[1] if len(sys.argv) > 1 else "day.log")
