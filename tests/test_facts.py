# The air facts: which fits which sniff, the pacing, and the book that remembers them.
import sys, os
sys.path.insert(0, "/w"); sys.path.insert(0, "/w/tests/stubs")
import facts

def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: sys.exit(1)

def diff(a, b): return a - b

check(len(facts.ORDER) == 12 and len(set(facts.ORDER)) == 12, "twelve facts")
check(all(len(facts.PAGES[k]) == 2 for k in facts.ORDER), "each is two pages of its bubble")
long = [(k, p) for k in facts.ORDER for p in facts.PAGES[k] if len(p) > 95]
check(not long, "every page is short enough for the bubble: %s" % long)
check(all(len(facts.TITLES[k]) <= 14 for k in facts.ORDER), "every title fits a row of the book")
text = " ".join(p for k in facts.ORDER for p in facts.PAGES[k]).lower()
check(" bits" not in text.replace("little bit cleaner", "") and "particles" in text, "it says particles, not bits")
check(not any(w in text for w in ("die", "death", "kill", "hospital", "deadly")), "nothing frightening in any of them")

# which facts fit which sniff
winter, summer = (1, 18), (7, 18)
check(facts.fitting(30, None, True, summer) == ["particles", "unseen", "traffic", "coughs", "quiet", "kerb"], "poor air on a walk: what it is, where it comes from, what to do: %s" % facts.fitting(30, None, True, summer))
check(facts.fitting(30, None, False, summer) == ["particles", "unseen", "indoors", "coughs"], "poor air at home: no walking advice")
check(facts.fitting(90, None, True, summer) == ["lungs", "stronger", "legs"], "the cleanest air on a walk: the good news")
check(facts.fitting(70, None, False, summer) == ["indoors", "lungs"], "good air at home")
check("changing" in facts.fitting(70, 55, False, summer) and "stronger" in facts.fitting(70, 55, False, summer) and "changing" not in facts.fitting(70, 66, False, summer), "a sniff much better than the last: air changes, and lungs like the change")
check("fires" in facts.fitting(50, None, False, winter) and "fires" not in facts.fitting(50, None, False, summer) and "fires" not in facts.fitting(50, None, False, (1, 9)), "wood fires: a winter evening's fact")
check("fires" in facts.fitting(50, None, False, None) and "fires" not in facts.fitting(80, None, False, None), "... or any time, if the clock isn't set; never in clean air")

# the book: one at a time, none twice until the child has heard them all
path = "/tmp/pompom_facts_test.json"
try: os.remove(path)
except OSError: pass
b = facts.Book(path)
check(b.heard == [] and b.ready(0, diff, "2026-10-05"), "an empty book, and it may speak")
first = b.next(30, None, True, summer, 0, diff, "2026-10-05")
check(first == "particles" and b.heard == ["particles"], "the first fact for poor air on a walk")
check(b.next(30, None, True, summer, 60000, diff, "2026-10-05") is None, "a minute later: not another one yet")
second = b.next(30, None, True, summer, 11 * 60000, diff, "2026-10-05")
check(second == "unseen", "ten minutes on: the next one that fits, not the same again")
check(b.next(30, None, True, summer, 60 * 60000, diff, "2026-10-05") is None, "two in a day is enough, however long the child waits")
third = b.next(30, None, True, summer, 61 * 60000, diff, "2026-10-06")
check(third == "traffic", "a new day, a new fact")
again = facts.Book(path)
check(again.heard == ["particles", "unseen", "traffic"] and again.today == 1 and again.day == "2026-10-06", "the book is remembered across a restart")
check(not again.ready(0, diff, "2026-10-06") or again.today < facts.PER_DAY, "... with the day's count")
open(path, "w").write("nonsense")
check(facts.Book(path).heard == [], "a spoilt file is an empty book, not a crash")
os.remove(path)

# clean air everywhere: the child still gets to hear where pollution comes from
b = facts.Book(path)
told = []
for i in range(14):
    k = b.pick(92, None, False, summer)
    if k is None: break
    told.append(k); b.told(k, i, None)
check(told[:2] == ["indoors", "lungs"] and "stronger" in told, "clean air at home: first the facts that fit")
check(all(k in told for k in ("particles", "unseen", "traffic", "fires", "coughs")), "... then the ones that are true anywhere")
check("quiet" not in told and "kerb" not in told and "legs" not in told and len(set(told)) == len(told), "... but walking advice waits for a walk, and none is repeated: %s" % told)
os.remove(path)

# round they come again, once the child has heard all twelve
b = facts.Book(path)
for k in facts.ORDER: b.told(k, 0, None)
check(len(b.heard) == 12 and b.pick(30, None, True, summer) == "particles" and b.round == [], "all twelve heard: they come round again from the start")
check(len(b.heard) == 12, "... and the book stays full")
os.remove(path)

# pretend air: every sniff may bring one, and nothing is written
p = facts.Book(path, save=False)
a = p.next(30, None, True, summer, 0, diff, "2026-10-05"); c = p.next(30, None, True, summer, 1, diff, "2026-10-05"); d = p.next(30, None, True, summer, 2, diff, "2026-10-05")
try: os.stat(path); kept = True
except OSError: kept = False
check((a, c, d) == ("particles", "unseen", "traffic") and not kept, "pretend air: a fact with every sniff, for showing it off, and none of it kept")
print("all facts tests passed")
