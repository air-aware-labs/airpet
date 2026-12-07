# power_probe_report.py — reads the log tools/powertest.py wrote on the device and says
# what each power state cost, as the cell's voltage slope. Runs under the MicroPython
# container like the tests. Slopes are relative: the first and last states are the same,
# so the difference between them is drift down the discharge curve.
import sys

def report(path):
    phases = []                     # [name, [(seconds, mV), ...]] in order
    for line in open(path).read().split("\n"):
        cols = line.split("\t")
        if len(cols) != 3 or cols[0] in ("start", "note", "usb"):
            if cols[0:1] == ["note"]:
                print("note:", cols[2])
            continue
        name, s, mv = cols[0], int(cols[1]), int(cols[2])
        if not phases or phases[-1][0] != name or s == 0:
            phases.append([name, []])
        phases[-1][1].append((s, mv))
    print("%-12s %-6s %-8s %-8s %s" % ("state", "mins", "from", "to", "mV per hour"))
    for name, points in phases:
        if len(points) < 2:
            continue
        (s0, v0), (s1, v1) = points[0], points[-1]
        hours = (s1 - s0) / 3600
        if hours <= 0:
            continue
        print("%-12s %-6d %-8s %-8s %+.0f" % (name, (s1 - s0) // 60, "%d mV" % v0, "%d mV" % v1, (v1 - v0) / hours))
    print("(a steeper fall is more current; compare states against each other, not against a battery's mAh)")

report(sys.argv[1] if len(sys.argv) > 1 else "power_probe.log")
