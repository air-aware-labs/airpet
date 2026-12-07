# tools/sniff_map.py: reading the sniff log the device writes (shared.FlashLog lines: when,
# uptime, kind, then taken, score, lat, lon, via).
import sys, time
sys.path.insert(0, "/w")
sys.path.insert(0, "/w/tools")
import sniff_map

failed = 0
def check(ok, what):
    global failed
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failed += 1

summer = time.mktime((2026, 7, 1, 23, 30, 0, 0, 0))     # 23:30 UTC is 00:30 BST the next day
winter = time.mktime((2026, 12, 1, 23, 30, 0, 0, 0))    # GMT: 23:30 stays 23:30
LOG = "/tmp/sniffs_test.log"
with open(LOG, "w") as f:
    f.write("\n".join([
        "%d\t10\tasked\t%d\t70\t51.500\t-0.120\twifi" % (summer, summer),
        "%d\t11\trepeat\tx1 of the line above" % summer,
        "%d\t12\tdropped\t3 older lines, never written" % summer,
        "-\t13\tbag\t-\t60\t51.501\t-0.121\twifi",       # taken before its clock was set
        "-\t14\tbag\t-\t50\t51.502\t-0.122\twifi",
        "-\t15\tbag\t-\t40\t51.503\t-0.123\twifi",
        "%d\t16\tunasked\t%d\t80\t51.504\t-0.124\thome" % (winter, winter),
        "torn li",                                        # a brownout's half line
    ]) + "\n")

s = sniff_map.read(LOG, None)
check(len(s) == 5, "five sniffs: repeat, dropped and torn lines are skipped: %d" % len(s))
check([x["score"] for x in s[:3]] == [60, 50, 40], "untimed sniffs keep the order they were logged in: %s" % [x["score"] for x in s[:3]])
check(s[3]["when"] == "2026-07-02 00:30", "times are UK local, British Summer Time included: %s" % s[3]["when"])
check(s[4]["when"] == "2026-12-01 23:30" and s[4]["via"] == "home", "... GMT in winter, and the home fallback is kept as such")
check(s[4]["colour"] == "#00C853" and s[0]["colour"] == "#8DD600", "each dot is in its air's band colour")
check([x["score"] for x in sniff_map.read(LOG, "2026-07-02")] == [70], "a date keeps only that UK day")

if failed:
    raise SystemExit("%d sniff map checks failed" % failed)
print("all sniff map tests passed")
